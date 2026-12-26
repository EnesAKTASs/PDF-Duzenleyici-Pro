"""Sağ Panel 'AI Sohbet' Sekmesi — Kaynaklı ([S.N]) Çoklu Belge RAG Asistanı."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY
from pdf_editor.core.ai_assistant import (
    DocumentRagIndex,
    build_chat_messages,
    estimate_request_budget,
    extract_best_snippet_for_citation,
    parse_page_citations,
    retrieve_relevant_chunks,
)
from pdf_editor.services.translator import (
    TRANSLATOR_PROVIDERS,
    is_local_endpoint,
    trigger_cancel_event,
)
from pdf_editor.ui.widgets import ModernTooltip


class AiChatPanel(ctk.CTkFrame):
    """Belgeyle (veya açık tüm sekmelerle) kaynak atıflı canlı streaming sohbet paneli."""

    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.pack(fill="both", expand=True)

        self._scope: str = "single"  # 'single' | 'multi'
        self._is_streaming: bool = False
        self._cancel_event: threading.Event | None = None
        self._req_gen: int = 0
        self._loaded_doc_key: str = ""
        self._messages: list[dict] = []
        self._stream_buf: list[str] = []
        self._flush_job: str | None = None
        self._stream_start_mark: str | None = None
        self._stream_accum_text: str = ""
        self._last_assistant_text: str = ""
        self._index_cache: dict[tuple[str, int, int], DocumentRagIndex] = {}
        self._citation_link_counter: int = 0
        self._citation_targets: dict[str, dict] = {}
        self._last_known_doc_map: dict[str, str] = {}

        self._build_ui()
        self.refresh_provider_badge()

    def _is_dark(self) -> bool:
        return getattr(self.app, "app_ui_theme", "cream") == "dark"

    def _build_ui(self):
        # 1) Üst Kontrol Satırı: Kapsam seçici + Temizle
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=6, pady=(6, 4))

        self.scope_seg = ctk.CTkSegmentedButton(
            top,
            values=["Bu PDF", "Açık Sekmeler"],
            command=self._on_scope_change,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["peach_bg"],
            selected_hover_color=COLORS["peach_hover"],
            unselected_color=COLORS["tab_bg"],
            text_color=COLORS["text_main"],
        )
        self.scope_seg.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.scope_seg.set("Bu PDF")

        self.btn_clear = ctk.CTkButton(
            top,
            text="Temizle",
            width=58,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            command=self.clear_history,
        )
        self.btn_clear.pack(side="right")
        ModernTooltip(self.btn_clear, "Bu belgenin kayıtlı AI sohbet geçmişini temizle")

        # 2) Sağlayıcı / Gizlilik rozeti
        self.btn_provider_pill = ctk.CTkButton(
            self,
            text="⚙ AI Ayarları",
            height=23,
            corner_radius=6,
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            command=self.app.open_translation_settings,
        )
        self.btn_provider_pill.pack(fill="x", padx=6, pady=(0, 4))
        ModernTooltip(self.btn_provider_pill, "Sağlayıcı, API anahtarı veya yerel Ollama ayarlarını aç")

        # 3) Tek Tık Hızlı Başlangıç Çipleri (açık width vererek 4 çipin hepsi tek satıra sığsın)
        chips_row = ctk.CTkFrame(self, fg_color="transparent")
        chips_row.pack(fill="x", padx=6, pady=(0, 4))
        self._chip_btns: list[ctk.CTkButton] = []
        for lbl, prompt_txt in (
            ("Özetle", "Bu belgenin temel amacını ve en önemli 6 noktasını [S.N] sayfa atıflarıyla özetle."),
            ("Ana Fikir", "Bu belgedeki ana argümanlar ve çıkarımlar nelerdir? Her maddeye [S.N] ekle."),
            ("Tarih/Sayı", "Belgedeki önemli tarihleri, yüzdeleri ve parasal/sayısal değerleri [S.N] ile listele."),
            ("Terimler", "Belgedeki en kritik teknik kavramları kısaca tanımlayıp [S.N] ile belirt."),
        ):
            cb = ctk.CTkButton(
                chips_row,
                text=lbl,
                width=42,
                height=24,
                corner_radius=12,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                fg_color=COLORS["sand_bg"],
                hover_color=COLORS["peach_bg"],
                border_width=1,
                border_color=COLORS["sand_border"],
                text_color=COLORS["sand_text"],
                command=lambda p=prompt_txt: self.send_question(p),
            )
            cb.pack(side="left", fill="x", expand=True, padx=1)
            self._chip_btns.append(cb)

        # Önce alt sabit alanları side="bottom" ile yerleştir ki küçük pencerede dahi asla kırpılmasınlar!
        # 6) Soru Giriş Kutusu
        inp_card = ctk.CTkFrame(
            self,
            fg_color=COLORS["bg_card"],
            corner_radius=8,
            border_width=1,
            border_color=COLORS["border"],
        )
        inp_card.pack(side="bottom", fill="x", padx=6, pady=(0, 6))
        inp_card.grid_columnconfigure(0, weight=1)

        self.entry_question = ctk.CTkTextbox(
            inp_card,
            height=56,
            wrap="word",
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            fg_color=COLORS["input_bg"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.entry_question.grid(row=0, column=0, sticky="ew", padx=(5, 4), pady=5)
        self.entry_question.bind("<Return>", self._on_input_return)

        self.btn_send = ctk.CTkButton(
            inp_card,
            text="Gönder",
            width=64,
            height=54,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color="#4F46E5",
            hover_color="#4338CA",
            text_color="#FFFFFF",
            command=self._on_send_or_stop,
        )
        self.btn_send.grid(row=0, column=1, padx=(0, 5), pady=5)

        self.lbl_status = ctk.CTkLabel(
            self,
            text="Hazır • [S.N] atıflarına tıklayınca ilgili sayfaya gider.",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLORS["text_muted"],
        )
        self.lbl_status.pack(side="bottom", fill="x", padx=8, pady=(0, 2))

        # 5) Son Yanıt İçin Hızlı Aksiyon Satırı
        act_row = ctk.CTkFrame(self, fg_color="transparent")
        act_row.pack(side="bottom", fill="x", padx=6, pady=(0, 3))
        self.btn_copy_last = ctk.CTkButton(
            act_row,
            text="📋 Kopyala",
            width=66,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=self._copy_last_answer,
        )
        self.btn_copy_last.pack(side="left", padx=(0, 2))

        self.btn_tts_last = ctk.CTkButton(
            act_row,
            text="🔊 Dinle",
            width=58,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=self._speak_last_answer,
        )
        self.btn_tts_last.pack(side="left", padx=(0, 2))
        ModernTooltip(self.btn_tts_last, "Son AI yanıtını mevcut sesli okuma motoruyla dinle")

        self.btn_add_note = ctk.CTkButton(
            act_row,
            text="📝 Nota Ekle",
            width=74,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            command=self._send_last_to_notepad,
        )
        self.btn_add_note.pack(side="left", padx=(0, 2))

        self.btn_full_summary = ctk.CTkButton(
            act_row,
            text="✨ Özetle",
            width=66,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color="#EEF2FF",
            hover_color="#E0E7FF",
            text_color="#3730A3",
            command=lambda: self.app.open_ai_summary_dialog(),
        )
        self.btn_full_summary.pack(side="right")

        # 4) Akıcı Zengin Sohbet Alanı (en son pack edilir; kalan tüm dikey alanı doldurur)
        self._feed_wrap = tk.Frame(self, bg=COLORS["input_bg"], highlightbackground=COLORS["border"], highlightthickness=1)
        self._feed_wrap.pack(fill="both", expand=True, padx=6, pady=(0, 4))
        self._feed_wrap.grid_columnconfigure(0, weight=1)
        self._feed_wrap.grid_rowconfigure(0, weight=1)

        self.chat_text = tk.Text(
            self._feed_wrap,
            wrap="word",
            bd=0,
            padx=9,
            pady=8,
            spacing2=2,
            spacing3=3,
            font=(FONT_FAMILY, 10),
            bg=COLORS["input_bg"],
            fg=COLORS["text_main"],
            insertbackground=COLORS["text_main"],
            state="disabled",
            cursor="arrow",
        )
        self.chat_text.grid(row=0, column=0, sticky="nsew")
        self._chat_scroll = ttk.Scrollbar(self._feed_wrap, orient="vertical", command=self.chat_text.yview)
        self._chat_scroll.grid(row=0, column=1, sticky="ns")
        self.chat_text.configure(yscrollcommand=self._chat_scroll.set)

        self._configure_text_tags()
        self._render_empty_hint()

    def _configure_text_tags(self):
        dark = self._is_dark()
        self.chat_text.tag_configure("user_hdr", font=(FONT_FAMILY, 9, "bold"), foreground="#93C5FD" if dark else "#1D4ED8", spacing1=6)
        self.chat_text.tag_configure("user_body", font=(FONT_FAMILY, 10), foreground=COLORS["text_main"], lmargin1=8, lmargin2=8, spacing3=4)
        self.chat_text.tag_configure("ai_hdr", font=(FONT_FAMILY, 9, "bold"), foreground="#C4B5FD" if dark else "#5B21B6", spacing1=8)
        self.chat_text.tag_configure("ai_body", font=(FONT_FAMILY, 10), foreground=COLORS["text_main"], lmargin1=4, lmargin2=4)
        self.chat_text.tag_configure("ai_err", font=(FONT_FAMILY, 10), foreground="#FCA5A5" if dark else "#991B1B", lmargin1=4, lmargin2=4)
        self.chat_text.tag_configure("hint", font=(FONT_FAMILY, 10), foreground=COLORS["text_muted"], lmargin1=6, lmargin2=6, spacing1=6)
        self.chat_text.tag_configure(
            "citation",
            font=(FONT_FAMILY, 9, "bold"),
            foreground="#C7D2FE" if dark else "#3730A3",
            background="#312E81" if dark else "#EEF2FF",
            underline=True,
        )
        self.chat_text.tag_bind("citation", "<Enter>", lambda _e: self.chat_text.configure(cursor="hand2"))
        self.chat_text.tag_bind("citation", "<Leave>", lambda _e: self.chat_text.configure(cursor="arrow"))

    def apply_theme(self):
        dark = self._is_dark()
        self._feed_wrap.configure(bg=COLORS["input_bg"], highlightbackground=COLORS["border"])
        self.chat_text.configure(bg=COLORS["input_bg"], fg=COLORS["text_main"], insertbackground=COLORS["text_main"])
        self.entry_question.configure(fg_color=COLORS["input_bg"], border_color=COLORS["sand_border"], text_color=COLORS["text_main"])
        self.scope_seg.configure(
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["peach_bg"],
            selected_hover_color=COLORS["peach_hover"],
            unselected_color=COLORS["tab_bg"],
            text_color=COLORS["text_main"],
        )
        for btn in (*self._chip_btns, self.btn_clear, self.btn_copy_last, self.btn_tts_last):
            btn.configure(
                fg_color=COLORS["sand_bg"],
                hover_color=COLORS["sand_hover"],
                border_color=COLORS["sand_border"],
                text_color=COLORS["sand_text"],
            )
        self.btn_add_note.configure(
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
        )
        self.btn_full_summary.configure(
            fg_color="#1E293B" if dark else "#EEF2FF",
            hover_color="#334155" if dark else "#E0E7FF",
            text_color="#C7D2FE" if dark else "#3730A3",
        )
        self.lbl_status.configure(text_color=COLORS["text_muted"])
        self._configure_text_tags()
        self.refresh_provider_badge()

    def refresh_provider_badge(self):
        cfg = self.app.translation_config
        pid = cfg.active_provider
        pcfg = cfg.get_provider_config(pid)
        mdl = pcfg.get("model") or TRANSLATOR_PROVIDERS[pid]["models"][0]
        is_local = (pid == "ollama") or (pid == "openai_compat" and is_local_endpoint(pcfg.get("base_url", "")))
        dark = self._is_dark()
        if not cfg.is_ready():
            self.btn_provider_pill.configure(
                text="⚠ API Anahtarı Gerekli — Ayarlar'ı Aç",
                fg_color="#450A0A" if dark else "#FEF2F2",
                hover_color="#7F1D1D" if dark else "#FEE2E2",
                text_color="#FCA5A5" if dark else "#991B1B",
            )
        elif is_local:
            self.btn_provider_pill.configure(
                text=f"🟢 Yerel • {mdl[:28]} (Cihazdan çıkmaz)",
                fg_color="#052E16" if dark else "#ECFDF5",
                hover_color="#064E3B" if dark else "#D1FAE5",
                text_color="#86EFAC" if dark else "#065F46",
            )
        else:
            self.btn_provider_pill.configure(
                text=f"☁ {TRANSLATOR_PROVIDERS[pid]['label'].split('(')[0].strip()} • {mdl[:22]}",
                fg_color="#1E293B" if dark else "#EEF2FF",
                hover_color="#334155" if dark else "#E0E7FF",
                text_color="#C7D2FE" if dark else "#3730A3",
            )

    def _on_scope_change(self, choice: str):
        self._scope = "multi" if "Açık" in choice else "single"
        lbl = "Tüm açık PDF sekmeleri" if self._scope == "multi" else "Yalnızca aktif PDF"
        self.lbl_status.configure(text=f"Kapsam: {lbl}")

    def _on_input_return(self, event):
        if event.state & 0x0001:  # Shift+Enter yeni satır
            return None
        if not self._is_streaming:
            self._on_send_or_stop()
        return "break"

    def _on_send_or_stop(self):
        if self._is_streaming:
            self.cancel_active_stream()
            return
        q = self.entry_question.get("1.0", "end-1c").strip()
        if not q:
            return
        self.entry_question.delete("1.0", "end")
        self.send_question(q)

    def load_for_active_doc(self, force: bool = False):
        if self.app.doc is None:
            self._loaded_doc_key = ""
            self._messages = []
            self._last_assistant_text = ""
            self._render_empty_hint()
            return
        doc_key = self.app._doc_cache_key()
        if not force and doc_key == self._loaded_doc_key:
            return
        if self._is_streaming:
            self.cancel_active_stream()
        self._loaded_doc_key = doc_key
        self._messages = self.app.translation_cache.get_chat_messages(doc_key, limit=60)
        self._last_assistant_text = ""
        self._render_all_messages()

    def clear_history(self):
        if self._is_streaming:
            self.cancel_active_stream()
        if self.app.doc is not None:
            self.app.translation_cache.clear_chat_messages(self.app._doc_cache_key())
        self._messages.clear()
        self._last_assistant_text = ""
        self._render_empty_hint()
        self.lbl_status.configure(text="Sohbet geçmişi temizlendi.")

    def append_external_exchange(self, user_prompt: str, assistant_reply: str):
        """Seçim balonu gibi dış araçlardan gelen soru/yanıtı doğrudan sohbet geçmişine aktarır."""
        self.load_for_active_doc()
        doc_key = self.app._doc_cache_key() if self.app.doc is not None else ""
        pid = self.app.translation_config.active_provider
        mdl = self.app.translation_config.get_provider_config(pid).get("model", "")
        self._messages.append({"role": "user", "content": user_prompt})
        self._messages.append({"role": "assistant", "content": assistant_reply, "provider": pid, "model": mdl})
        self._last_assistant_text = assistant_reply
        if doc_key:
            self.app.translation_cache.append_chat_message(doc_key, "user", user_prompt, scope=self._scope)
            self.app.translation_cache.append_chat_message(doc_key, "assistant", assistant_reply, provider=pid, model=mdl, scope=self._scope)
        self._render_all_messages()

    def _render_empty_hint(self):
        self._citation_targets.clear()
        self.chat_text.configure(state="normal")
        self.chat_text.delete("1.0", "end")
        if self.app.doc is None:
            msg = "Bir PDF belgesi açın ve belge içeriği hakkında sorular sorun.\n\n• Tıklanabilir [S.N] sayfa atıfları\n• Çoklu sekme çapraz arama\n• Kayıtlı sohbet geçmişi"
        else:
            msg = (
                "Bu belgeyle sohbet etmeye hazırsınız!\n\n"
                "Örnek sorular:\n"
                "• “Bu belgenin temel amacı nedir?”\n"
                "• “5. sayfada hangi değerler veriliyor?”\n"
                "• “Sonuç ve önerileri madde madde yaz”"
            )
        self.chat_text.insert("end", msg, "hint")
        self.chat_text.configure(state="disabled")

    def _render_all_messages(self):
        self._citation_targets.clear()
        if not self._messages:
            self._render_empty_hint()
            return
        self.chat_text.configure(state="normal")
        self.chat_text.delete("1.0", "end")
        for m in self._messages:
            role = m.get("role", "user")
            txt = str(m.get("content") or "")
            if role == "user":
                self.chat_text.insert("end", "Siz\n", "user_hdr")
                self.chat_text.insert("end", f"{txt}\n", "user_body")
            else:
                meta = m.get("model") or m.get("provider") or ""
                hdr = f"AI Asistan ({meta[:22]})\n" if meta else "AI Asistan\n"
                self.chat_text.insert("end", hdr, "ai_hdr")
                self._insert_text_with_citations(txt, source_hint=txt)
                self.chat_text.insert("end", "\n")
                self._last_assistant_text = txt
        self.chat_text.see("end")
        self.chat_text.configure(state="disabled")

    def _insert_text_with_citations(self, text: str, *, source_hint: str = ""):
        cites = parse_page_citations(text)
        if not cites:
            self.chat_text.insert("end", text, "ai_body")
            return
        pos = 0
        for c in cites:
            if c["start"] > pos:
                self.chat_text.insert("end", text[pos : c["start"]], "ai_body")
            self._citation_link_counter += 1
            tag_name = f"cite_{self._citation_link_counter}"
            ctx_around = text[max(0, c["start"] - 140) : c["end"] + 40]
            self._citation_targets[tag_name] = {
                "doc_label": c["doc_label"],
                "page_idx": c["page_idx"],
                "snippet_hint": ctx_around or source_hint,
            }
            self.chat_text.insert("end", c["label"], ("citation", tag_name))
            self.chat_text.tag_bind(tag_name, "<Button-1>", lambda _e, tn=tag_name: self._on_citation_clicked(tn))
            pos = c["end"]
        if pos < len(text):
            self.chat_text.insert("end", text[pos:], "ai_body")

    def _on_citation_clicked(self, tag_name: str):
        info = self._citation_targets.get(tag_name)
        if not info:
            return
        self.app.jump_to_ai_citation(
            doc_label=info.get("doc_label", ""),
            page_idx=int(info.get("page_idx", 0)),
            snippet_hint=info.get("snippet_hint", ""),
        )

    def _build_indices_for_scope(self) -> tuple[list[DocumentRagIndex], bool, str]:
        """Aktif belge veya tüm açık sekmeler için önbellekli saf Python BM25 dizinini döndürür."""
        import os

        targets: list[tuple[str, str, object, list]] = []
        if self._scope == "multi" and len(self.app._tab_order) >= 2:
            self.app._save_active_tab_snapshot(prune_passive=False)
            for tid in self.app._tab_order:
                st = self.app._tabs.get(tid) or {}
                d = st.get("doc")
                dp = st.get("doc_path") or ""
                if d is None:
                    continue
                lbl = os.path.basename(dp) if dp else f"Sekme_{tid}"
                dk = self.app.translation_cache.normalize_doc_key(dp, (d.metadata or {}).get("title") or "")
                toc_l = list(st.get("toc_all_entries") or [])
                targets.append((dk, lbl, d, toc_l))
        else:
            if self.app.doc is None:
                return [], False, ""
            dp = self.app.doc_path or ""
            lbl = os.path.basename(dp) if dp else "Belge.pdf"
            targets.append((self.app._doc_cache_key(), lbl, self.app.doc, list(self.app._toc_all_entries or [])))

        out_indices: list[DocumentRagIndex] = []
        for dk, lbl, d, toc_l in targets:
            # Sayfa sayısı, TOC ve sayfa düzenleme sürümüne göre (OCR sonrası tazelensin) önbellekle
            ver_sum = sum(self.app._page_versions.values()) if (d is self.app.doc and hasattr(self.app, "_page_versions")) else 0
            ver_key = (dk, int(d.page_count), len(toc_l), ver_sum)
            cached = self._index_cache.get(ver_key)
            if cached is None:
                cached = DocumentRagIndex.from_pymupdf_doc(d, dk, lbl, toc_entries=toc_l)
                if len(self._index_cache) >= 8:
                    self._index_cache.pop(next(iter(self._index_cache)))
                self._index_cache[ver_key] = cached
            out_indices.append(cached)
        is_multi = len(out_indices) > 1
        title = (self.app.doc.metadata or {}).get("title") or (out_indices[0].doc_label if out_indices else "")
        return out_indices, is_multi, str(title or "")

    def send_question(self, question: str):
        clean_q = (question or "").strip()
        if not clean_q:
            return
        if self.app.doc is None:
            self.lbl_status.configure(text="Önce bir PDF belgesi açın.")
            return
        self.load_for_active_doc()
        self.refresh_provider_badge()
        if not self.app.translation_config.is_ready():
            self.lbl_status.configure(text="⚠ API anahtarı veya Ollama ayarlı değil.")
            self.app.open_translation_settings()
            return

        indices, is_multi, doc_title = self._build_indices_for_scope()
        if not indices or not any(idx.has_text_layer for idx in indices):
            self.lbl_status.configure(text="⚠ Metin katmanı yok! Önce 'OCR' ile metin ekleyin.")
            self.chat_text.configure(state="normal")
            self.chat_text.insert("end", "\nAI Asistan\n", "ai_hdr")
            self.chat_text.insert(
                "end",
                "Bu PDF taranmış görsel gibi görünüyor (metin katmanı bulunamadı). "
                "Yorum & Not → Sayfaya OCR / Tüm Belge OCR çalıştırdıktan sonra tekrar sorabilirsiniz.\n",
                "ai_err",
            )
            self.chat_text.see("end")
            self.chat_text.configure(state="disabled")
            return

        chunks = retrieve_relevant_chunks(indices, clean_q, top_k=10 if is_multi else 8, char_budget=18000)
        if not chunks:
            self.lbl_status.configure(text="Bu soruyla eşleşen metin bölümü bulunamadı.")
            return

        cfg = self.app.translation_config
        pid = cfg.active_provider
        pcfg = cfg.get_provider_config(pid)
        mdl = pcfg.get("model") or TRANSLATOR_PROVIDERS[pid]["models"][0]
        doc_key = self.app._doc_cache_key()
        budget = estimate_request_budget(sum(len(c.text) for c in chunks) + len(clean_q), pid, pcfg.get("base_url", ""))

        sys_p, api_msgs = build_chat_messages(
            clean_q,
            chunks,
            history=self._messages[-8:],
            multi_doc=is_multi,
            doc_title=doc_title[:80],
        )

        # Kullanıcı mesajını hemen göster ve kaydet
        self._messages.append({"role": "user", "content": clean_q})
        self.app.translation_cache.append_chat_message(doc_key, "user", clean_q, scope=self._scope)

        self.chat_text.configure(state="normal")
        if len(self._messages) == 1:
            self.chat_text.delete("1.0", "end")
        self.chat_text.insert("end", "Siz\n", "user_hdr")
        self.chat_text.insert("end", f"{clean_q}\n", "user_body")
        self.chat_text.insert("end", f"AI Asistan ({mdl[:22]})\n", "ai_hdr")
        self._stream_start_mark = self.chat_text.index("end-1c")
        self.chat_text.mark_set("ai_stream_start", self._stream_start_mark)
        self.chat_text.mark_gravity("ai_stream_start", "left")
        self.chat_text.see("end")
        self.chat_text.configure(state="disabled")

        self._cancel_active_stream_only()
        self._is_streaming = True
        self._stream_accum_text = ""
        self._stream_buf.clear()
        self._req_gen += 1
        gen = self._req_gen
        cancel_ev = threading.Event()
        self._cancel_event = cancel_ev
        self.btn_send.configure(text="⏹ Durdur", fg_color="#DC2626", hover_color="#B91C1C")
        self.lbl_status.configure(
            text=f"Yanıtlanıyor... ({len(chunks)} kaynak bölüm • ~{budget['tokens']} token)"
        )

        self.app._ui_dispatcher.begin_work()

        def worker():
            try:
                full = self.app.translator_service.stream_chat(
                    provider=pid,
                    provider_cfg=pcfg,
                    system_prompt=sys_p,
                    messages=api_msgs,
                    temperature=0.2,
                    max_tokens=4096,
                    on_chunk=lambda ch: self.app._ui_dispatcher.post(self._on_stream_chunk, gen, ch),
                    cancel_event=cancel_ev,
                    on_model_resolved=lambda mid: self.app._ui_dispatcher.post(
                        self.app.translation_config.persist_resolved_model, pid, mid
                    ),
                )
                if not cancel_ev.is_set():
                    self.app._ui_dispatcher.post(self._on_stream_done, gen, doc_key, full, pid, mdl, len(chunks))
            except Exception as exc:
                if not cancel_ev.is_set():
                    self.app._ui_dispatcher.post(self._on_stream_error, gen, str(exc))
            finally:
                self.app._ui_dispatcher.post(self.app._ui_dispatcher.end_work)

        threading.Thread(target=worker, name="pdfpro-ai-chat", daemon=True).start()

    def _cancel_active_stream_only(self):
        if self._flush_job is not None:
            try:
                self.after_cancel(self._flush_job)
            except Exception:
                pass
            self._flush_job = None
        if self._cancel_event is not None:
            trigger_cancel_event(self._cancel_event)
            self._cancel_event = None

    def cancel_active_stream(self):
        self._req_gen += 1
        self._cancel_active_stream_only()
        self._is_streaming = False
        if self.winfo_exists():
            self.btn_send.configure(text="Gönder", fg_color="#4F46E5", hover_color="#4338CA")
            self.lbl_status.configure(text="İstek durduruldu.")

    def _flush_stream_chunks(self):
        self._flush_job = None
        if not self._stream_buf or not self.winfo_exists():
            self._stream_buf.clear()
            return
        piece = "".join(self._stream_buf)
        self._stream_buf.clear()
        self._stream_accum_text += piece
        self.chat_text.configure(state="normal")
        self.chat_text.insert("end", piece, "ai_body")
        self.chat_text.see("end")
        self.chat_text.configure(state="disabled")

    def _on_stream_chunk(self, gen: int, chunk: str):
        if gen != self._req_gen or not self.winfo_exists() or not chunk:
            return
        self._stream_buf.append(chunk)
        if self._flush_job is None:
            self._flush_job = self.after(35, self._flush_stream_chunks)

    def _on_stream_done(self, gen: int, doc_key: str, full_text: str, pid: str, mdl: str, src_count: int):
        if gen != self._req_gen or not self.winfo_exists():
            return
        if self._flush_job is not None:
            try:
                self.after_cancel(self._flush_job)
            except Exception:
                pass
            self._flush_job = None
        self._stream_buf.clear()
        self._is_streaming = False
        self.btn_send.configure(text="Gönder", fg_color="#4F46E5", hover_color="#4338CA")

        final_txt = (full_text or self._stream_accum_text).strip()
        if not final_txt:
            self._on_stream_error(gen, "Model boş yanıt döndürdü.")
            return

        # Akış metnini tıklanabilir [S.N] atıflarla zenginleştirilmiş haliyle değiştir
        self.chat_text.configure(state="normal")
        try:
            self.chat_text.delete("ai_stream_start", "end")
        except Exception:
            pass
        self._insert_text_with_citations(final_txt, source_hint=final_txt)
        self.chat_text.insert("end", "\n")
        self.chat_text.see("end")
        self.chat_text.configure(state="disabled")

        self._last_assistant_text = final_txt
        self._messages.append({"role": "assistant", "content": final_txt, "provider": pid, "model": mdl})
        self.app.translation_cache.append_chat_message(doc_key, "assistant", final_txt, provider=pid, model=mdl, scope=self._scope)
        self.lbl_status.configure(text=f"✓ Tamamlandı ({src_count} kaynak bölüm incelendi).")

    def _on_stream_error(self, gen: int, err_msg: str):
        if gen != self._req_gen or not self.winfo_exists():
            return
        if self._flush_job is not None:
            try:
                self.after_cancel(self._flush_job)
            except Exception:
                pass
            self._flush_job = None
        self._stream_buf.clear()
        self._is_streaming = False
        self.btn_send.configure(text="Gönder", fg_color="#4F46E5", hover_color="#4338CA")
        self.chat_text.configure(state="normal")
        self.chat_text.insert("end", f"⚠ {err_msg}\n", "ai_err")
        self.chat_text.see("end")
        self.chat_text.configure(state="disabled")
        self.lbl_status.configure(text="⚠ Yanıt alınamadı.")

    def _copy_last_answer(self):
        if not self._last_assistant_text:
            return
        self.app.clipboard_clear()
        self.app.clipboard_append(self._last_assistant_text)
        self.lbl_status.configure(text="✓ Son AI yanıtı panoya kopyalandı.")

    def _speak_last_answer(self):
        if not self._last_assistant_text:
            return
        self.app.speak_custom_text_aloud(self._last_assistant_text, label="AI Yanıtı")

    def _send_last_to_notepad(self):
        if not self._last_assistant_text:
            return
        self.app.append_text_to_notepad(self._last_assistant_text, heading="AI Sohbet Notu")
        self.lbl_status.configure(text="✓ Son yanıt Çalışma Notlarına eklendi.")

    def invalidate_doc_cache(self, doc_key: str | None = None):
        if doc_key is None:
            self._index_cache.clear()
            return
        for k in [k for k in self._index_cache if k[0] == doc_key]:
            self._index_cache.pop(k, None)

    def cleanup(self):
        self.cancel_active_stream()
