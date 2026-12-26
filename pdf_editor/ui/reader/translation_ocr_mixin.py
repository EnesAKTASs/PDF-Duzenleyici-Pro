"""Hibrit AI çeviri, metin işaretleme/düzenleme, Windows OCR, arama, kısayollar ve güncelleme bağlantıları."""

from pdf_editor.ui.reader._shared import *  # noqa: F401, F403


class ReaderTranslationOcrMixin:
    """Hibrit AI çeviri, metin işaretleme/düzenleme, Windows OCR, arama, kısayollar ve güncelleme bağlantıları."""

    # ======================== 11b. HİBRİT YAPAY ZEKÂ BAĞLAMLI ÇEVİRİ ========================
    def open_translation_settings(self):
        if getattr(self.translation_config, "last_load_warning", None):
            warn_msg = self.translation_config.last_load_warning
            self.translation_config.last_load_warning = None
            try:
                self.status_label.configure(text=f"⚠ {warn_msg}")
            except Exception:
                pass
            messagebox.showwarning("Çeviri Ayarları Uyarısı", warn_msg)
        if self._trans_dialog is not None and self._trans_dialog.winfo_exists():
            self._trans_dialog.lift()
            self._trans_dialog.focus()
            return
        self._trans_dialog = TranslationSettingsDialog(
            self,
            self.translation_config,
            on_saved=self._on_translation_settings_saved,
        )

    def _on_translation_settings_saved(self):
        if hasattr(self, "_sync_translate_cfg_btn_styles"):
            self._sync_translate_cfg_btn_styles()
        if hasattr(self, "ai_chat_panel"):
            self.ai_chat_panel.refresh_provider_badge()
        pid = self.translation_config.active_provider
        model = self.translation_config.get_provider_config(pid).get("model", "")
        self.status_label.configure(text=f"✓ Çeviri ayarları güncellendi ({TRANSLATOR_PROVIDERS[pid]['label']} • {model}).")
        if self._translation_popup is not None and self._translation_popup.winfo_exists() and self._trans_last_ctx is not None:
            self.translate_current_selection(bypass_cache=True)

    def _cancel_active_translation(self):
        self._trans_req_gen += 1
        if self._trans_cancel_event is not None:
            trigger_cancel_event(self._trans_cancel_event)
            self._trans_cancel_event = None

    def _close_translation_popup(self):
        self._cancel_active_translation()
        if self._translation_popup is not None:
            try:
                self._translation_popup.destroy()
            except Exception:
                pass
            self._translation_popup = None

    def _get_selection_screen_box(self, p_entry: dict, lo: int, hi: int) -> tuple[int, int, int, int]:
        line_rects = build_line_selection_rects(p_entry["chars"], lo, hi)
        if not line_rects:
            c0 = p_entry["chars"][lo]
            line_rects = [(c0[0], c0[1], c0[2], c0[3])]
        vx0 = self.canvas.canvasx(0)
        vy0 = self.canvas.canvasy(0)
        canv_off_x = self.canvas.winfo_rootx() - self.winfo_rootx()
        canv_off_y = self.canvas.winfo_rooty() - self.winfo_rooty()
        return (
            int(min(r[0] for r in line_rects) - vx0 + canv_off_x),
            int(min(r[1] for r in line_rects) - vy0 + canv_off_y),
            int(max(r[2] for r in line_rects) - vx0 + canv_off_x),
            int(max(r[3] for r in line_rects) - vy0 + canv_off_y),
        )

    def _get_current_toc_section_title(self, page_idx: int) -> str:
        best = ""
        for _, title, p_i in self._toc_all_entries:
            if p_i <= page_idx:
                best = title
            else:
                break
        return best

    def translate_current_selection(
        self,
        bypass_cache: bool = False,
        simplify: bool = False,
        task_mode: str | None = None,
        use_fresh_selection: bool = False,
    ):
        if self.doc is None:
            return
        eff_mode = task_mode or ("simplify" if simplify else "translate")
        has_sel = self._last_sel_page_and_range is not None or bool(self._last_sel_spans)
        is_fresh_sel = (not bypass_cache) and has_sel and (
            eff_mode == "translate" or use_fresh_selection or self._trans_last_ctx is None
        )

        if is_fresh_sel:
            spans = list(self._last_sel_spans) if self._last_sel_spans else [self._last_sel_page_and_range]
            if len(spans) == 1:
                sel_page_or_idx, lo, hi = spans[0]
                p_entry = self._get_rendered_page_by_id(sel_page_or_idx)
                if p_entry is None and 0 <= sel_page_or_idx < len(self._rendered_pages):
                    p_entry = self._rendered_pages[sel_page_or_idx]
                if p_entry is None:
                    return
                page_idx = p_entry["page_idx"]
                page = self.doc[page_idx]
                raw_text_data = self._get_cached_raw_text(page_idx, page)
                del page
                selected_text, context_snippet, is_word = extract_selection_context(raw_text_data[0], lo, hi)
                anchor_pe, anchor_lo, anchor_hi = p_entry, lo, hi
            else:
                raw_sel = self._extract_text_for_spans(spans)
                selected_text = clean_pdf_selection_text(raw_sel)
                p0, lo0, _ = spans[0]
                p1, _, hi1 = spans[-1]
                page0 = self.doc[p0]
                rc0 = self._get_cached_raw_text(p0, page0)[0]
                del page0
                page1 = self.doc[p1]
                rc1 = self._get_cached_raw_text(p1, page1)[0]
                del page1
                pre_ctx = extract_selected_string(rc0, max(0, lo0 - 260), len(rc0) - 1) if rc0 else ""
                post_ctx = extract_selected_string(rc1, 0, min(len(rc1) - 1, hi1 + 260)) if rc1 else ""
                context_snippet = clean_pdf_selection_text(f"{pre_ctx}\n{post_ctx}")
                is_word = False
                page_idx = p0
                anchor_pe = self._get_rendered_page_by_id(p0) or self._get_rendered_page_by_id(p1)
                anchor_lo, anchor_hi = (lo0, len(anchor_pe["chars"]) - 1) if anchor_pe and anchor_pe["page_idx"] == p0 else (0, hi1)
                if anchor_pe is None:
                    return
                lo, hi = anchor_lo, anchor_hi

            if not selected_text:
                return
            sel_box = self._get_selection_screen_box(anchor_pe, anchor_lo, min(anchor_hi, len(anchor_pe["chars"]) - 1))
            end_c = anchor_pe["chars"][min(anchor_hi, len(anchor_pe["chars"]) - 1)]
            anchor_cx = end_c[2] + 6
            anchor_cy = (end_c[1] + end_c[3]) * 0.5
            disp_pt = pymupdf.Point(anchor_cx - anchor_pe["x"], anchor_cy - anchor_pe["y"]) * anchor_pe["inv_pix_mat"]
            ctx = {
                "page_idx": page_idx,
                "lo": lo,
                "hi": hi,
                "selected_text": selected_text,
                "context_snippet": context_snippet,
                "is_word": is_word,
                "sel_box": sel_box,
                "anchor_disp_pt": (float(disp_pt.x) - 8.0, float(disp_pt.y) - 10.0),
            }
            self._trans_last_ctx = ctx
        elif self._trans_last_ctx is not None:
            ctx = self._trans_last_ctx
            page_idx = ctx["page_idx"]
            selected_text = ctx["selected_text"]
            context_snippet = ctx["context_snippet"]
            is_word = is_short_word_query(selected_text)
            live_pe = self._get_rendered_page_by_id(page_idx)
            if live_pe is not None and ctx["hi"] < len(live_pe["chars"]):
                sel_box = self._get_selection_screen_box(live_pe, ctx["lo"], ctx["hi"])
                ctx["sel_box"] = sel_box
            else:
                sel_box = ctx["sel_box"]
        else:
            return

        pid = self.translation_config.active_provider
        pcfg = self.translation_config.get_provider_config(pid)
        model = pcfg.get("model") or TRANSLATOR_PROVIDERS[pid]["models"][0]
        domain = self.translation_config.data.get("domain", "Genel & Akademik")
        direction = self.translation_config.data.get("direction", TRANSLATION_DIRECTIONS[0])
        provider_short = f"{pid} • {model[:24]}"
        mode_labels = {
            "simplify": "Sade Anlatım",
            "summarize": "Maddeli Özet",
            "bullets": "Maddeli Çıkarım",
            "explain": "Kavram Açıklama",
            "terms": "Anahtar Terimler",
        }
        mode_label = mode_labels.get(eff_mode, "Kelime + Bağlam" if is_word else "Bağlamlı Çeviri")

        if self._translation_popup is not None:
            try:
                self._translation_popup.destroy()
            except Exception:
                pass
        tb_rect = (
            self._selection_toolbar.bar_rect
            if self._selection_toolbar is not None and self._selection_toolbar.winfo_exists()
            else None
        )
        self._translation_popup = TranslationBubblePopup(
            self,
            sel_x0=sel_box[0],
            sel_y0=sel_box[1],
            sel_x1=sel_box[2],
            sel_y1=sel_box[3],
            source_preview=selected_text,
            mode_label=mode_label,
            provider_label=provider_short,
            on_pin_sticky=self._pin_translation_as_sticky,
            on_copy=self._copy_translation_text,
            on_retry=lambda: self.translate_current_selection(bypass_cache=True, task_mode=eff_mode),
            on_simplify=lambda: self.translate_current_selection(bypass_cache=False, task_mode="simplify"),
            on_summarize=lambda: self.translate_current_selection(bypass_cache=False, task_mode="summarize"),
            on_explain=lambda: self.translate_current_selection(bypass_cache=False, task_mode="explain"),
            on_add_glossary=self._add_term_from_translation_bubble,
            on_speak=lambda txt: self.speak_custom_text_aloud(txt, label="AI Çıktısı"),
            on_continue_chat=lambda txt: self._send_bubble_to_ai_chat(selected_text, txt),
            on_open_settings=self.open_translation_settings,
            on_close=self._close_translation_popup,
            toolbar_rect=tb_rect,
        )

        if self._selection_toolbar is not None and self._selection_toolbar.winfo_exists():
            self._selection_toolbar.lift()

        if not self.translation_config.is_ready():
            self._translation_popup.set_error(
                "Henüz bir Yapay Zekâ API anahtarı girilmedi veya yerel Ollama seçilmedi.\n\n"
                "Sağ üstteki ⚙ Ayarlar butonuna basıp Gemini, OpenAI, Claude, Groq/DeepSeek API anahtarınızı "
                "girin veya ücretsiz Ollama (Yerel) sağlayıcısını seçin.",
                status_badge="⚙ Kurulum Gerekli",
                highlight_settings=True,
            )
            self.status_label.configure(text="Çeviri için AI ayarlarından API anahtarı girin veya Ollama seçin.")
            return

        doc_key = self._doc_cache_key()
        glossary_terms = self.translation_cache.get_glossary_terms(doc_key)
        glossary_sig = self.translation_cache.get_glossary_signature(doc_key, terms=glossary_terms)

        cache_key = self.translation_cache.make_key(
            pid, model, domain, eff_mode == "simplify", selected_text, context_snippet, direction,
            task_mode=eff_mode, glossary_sig=glossary_sig,
        )
        if not bypass_cache:
            cached_res = self.translation_cache.get(cache_key)
            if cached_res:
                self._translation_popup.set_final_text(cached_res, status_text="⚡ Önbellekten")
                return

        self._cancel_active_translation()
        req_gen = self._trans_req_gen
        cancel_ev = threading.Event()
        self._trans_cancel_event = cancel_ev

        doc_title = (self.doc.metadata or {}).get("title") or (os.path.basename(self.doc_path) if self.doc_path else "")
        sec_title = self._get_current_toc_section_title(ctx["page_idx"])
        if eff_mode in ("bullets", "terms"):
            system_prompt, user_prompt = build_selection_ai_prompts(
                selected_text,
                context_snippet,
                action=eff_mode,
                doc_title=doc_title[:80],
                section_title=sec_title[:80],
            )
        else:
            system_prompt, user_prompt = build_translation_prompts(
                selected_text,
                context_snippet,
                domain=domain,
                simplify=(eff_mode == "simplify"),
                direction=direction,
                doc_title=doc_title[:80],
                section_title=sec_title[:80],
                task_mode=eff_mode,
                glossary_terms=glossary_terms,
            )
        temperature = float(self.translation_config.data.get("temperature", 0.2))

        self._ui_dispatcher.begin_work()

        def worker():
            try:
                full_text = self.translator_service.stream_translate(
                    provider=pid,
                    provider_cfg=pcfg,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    on_chunk=lambda ch: self._ui_dispatcher.post(self._on_translation_chunk, req_gen, ch),
                    cancel_event=cancel_ev,
                    on_model_resolved=lambda mid: self._ui_dispatcher.post(
                        self.translation_config.persist_resolved_model, pid, mid
                    ),
                )
                if not cancel_ev.is_set():
                    if full_text:
                        self.translation_cache.put_and_add_history(
                            cache_key, doc_key, page_idx, eff_mode, selected_text, full_text, pid, model
                        )
                    self._ui_dispatcher.post(self._on_translation_done, req_gen, full_text)
            except Exception as exc:
                if not cancel_ev.is_set():
                    err_kind = getattr(exc, "kind", "general")
                    self._ui_dispatcher.post(self._on_translation_error, req_gen, str(exc), err_kind)
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _add_term_from_translation_bubble(self, result_text: str):
        if self.doc is None or self._trans_last_ctx is None:
            return
        extracted = parse_extracted_terms(result_text)
        if len(extracted) >= 2:
            doc_key = self._doc_cache_key()
            ok = messagebox.askyesno(
                "Toplu Terim Ekleme",
                f"Çıkarılan {len(extracted)} terim Belge Terim Sözlüğü'ne eklensin mi?\n\n"
                + "\n".join(f"• {s} → {t}" for s, t in extracted[:8])
                + ("\n..." if len(extracted) > 8 else ""),
            )
            if ok:
                for src_t, tgt_t in extracted:
                    self.translation_cache.set_glossary_term(doc_key, src_t, tgt_t)
                self._refresh_glossary_and_history_panel()
                self.status_label.configure(text=f"✓ {len(extracted)} terim Belge Sözlüğü'ne eklendi.")
            return
        src_default = " ".join(self._trans_last_ctx["selected_text"].split()).strip()[:80]
        tgt_guess = ""
        for ln in (result_text or "").splitlines():
            clean = ln.strip().lstrip("•-*").strip()
            if ":" in clean and clean.split(":", 1)[0].lower().startswith("bağlamdaki"):
                clean = clean.split(":", 1)[1].strip()
            if clean:
                tgt_guess = clean[:80]
                break
        if not src_default:
            return
        val = ctk.CTkInputDialog(
            text=f"'{src_default}' terimi için bu belgede kullanılacak Türkçe karşılığı yazın:",
            title="Belge Terim Sözlüğüne Sabitle",
        ).get_input()
        target_term = (val or "").strip() if val is not None else tgt_guess
        if val is None or not target_term:
            return
        self.translation_cache.set_glossary_term(self._doc_cache_key(), src_default, target_term)
        self._refresh_glossary_and_history_panel()
        self.status_label.configure(text=f"✓ Terim sözlüğe eklendi: {src_default} → {target_term}")

    def _send_bubble_to_ai_chat(self, src_text: str, ai_reply: str):
        self._close_translation_popup()
        self.open_ai_chat_panel()
        if hasattr(self, "ai_chat_panel"):
            short_src = src_text.strip()
            if len(short_src) > 320:
                short_src = short_src[:317] + "..."
            self.ai_chat_panel.append_external_exchange(f"Seçili metin:\n“{short_src}”", ai_reply.strip())

    def open_ai_chat_panel(self):
        if str(self.right_panel) not in self.paned_window.panes():
            self.toggle_right_panel()
        self.right_tabs.set("AI Sohbet")
        if hasattr(self, "ai_chat_panel"):
            self.ai_chat_panel.refresh_provider_badge()
            self.ai_chat_panel.load_for_active_doc()
            try:
                self.ai_chat_panel.entry_question.focus_set()
            except Exception:
                pass
        return getattr(self, "ai_chat_panel", None)

    def open_ai_summary_dialog(
        self,
        *,
        initial_scope: str = "all",
        initial_range_str: str = "",
        initial_section_title: str = "",
        initial_selection_text: str = "",
        auto_start: bool = False,
    ):
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Özetlemek için önce bir PDF belgesi açın.")
            return None
        existing = getattr(self, "_ai_summary_dialog", None)
        if existing is not None and existing.winfo_exists():
            try:
                existing._on_close()
            except Exception:
                pass
        if not initial_selection_text and self.selected_text.strip() and initial_scope == "selection":
            initial_selection_text = self.selected_text.strip()
        dlg = AiSummaryDialog(
            self,
            initial_scope=initial_scope,
            initial_range_str=initial_range_str,
            initial_section_title=initial_section_title,
            initial_selection_text=initial_selection_text,
            auto_start=auto_start,
        )
        self._ai_summary_dialog = dlg
        return dlg

    def summarize_toc_section(self, start_page_idx: int, title_txt: str = ""):
        if self.doc is None or not self._toc_all_entries:
            self.open_ai_summary_dialog(initial_scope="page", auto_start=False)
            return None
        hit_i = 0
        for idx, (_lvl, t_lbl, p_i) in enumerate(self._toc_all_entries):
            if p_i == start_page_idx and (not title_txt or title_txt in t_lbl or t_lbl in title_txt):
                hit_i = idx
                break
        p0, p1, resolved_title = format_toc_section_range(self._toc_all_entries, hit_i, self.total_pages)
        r_str = f"{p0 + 1}-{p1 + 1}" if p1 > p0 else f"{p0 + 1}"
        return self.open_ai_summary_dialog(
            initial_scope="range",
            initial_range_str=r_str,
            initial_section_title=resolved_title,
            auto_start=False,
        )

    def handle_selection_ai_action(self, action: str):
        if self.doc is None:
            return
        if not self._last_sel_spans and self._last_sel_page_and_range is None and self._trans_last_ctx is None:
            messagebox.showinfo("Metin Seçin", "Bu işlem için önce PDF üzerinde bir kelime veya cümle seçin.")
            return
        if action == "chat":
            sel_txt = (self.selected_text or (self._trans_last_ctx or {}).get("selected_text") or "").strip()
            panel = self.open_ai_chat_panel()
            if panel is not None and sel_txt:
                short_s = sel_txt[:600]
                panel.entry_question.delete("1.0", "end")
                panel.entry_question.insert("1.0", f"Şu ifadeyi bağlamında açıkla: “{short_s}”")
            return
        self.translate_current_selection(bypass_cache=False, task_mode=action, use_fresh_selection=True)

    def jump_to_ai_citation(self, doc_label: str = "", page_idx: int = 0, snippet_hint: str = ""):
        """[S.N] veya [belge.pdf • S.N] atıfına tıklandığında ilgili sekmeye ve sayfaya atlar ve alıntıyı vurgular."""
        if doc_label:
            dl_low = doc_label.strip().lower()
            for tid in self._tab_order:
                tp = self.doc_path if tid == self._active_tab_id else (self._tabs.get(tid) or {}).get("doc_path")
                if not tp:
                    continue
                bn = os.path.basename(tp).lower()
                if bn == dl_low or dl_low in bn:
                    if tid != self._active_tab_id:
                        self.switch_tab(tid)
                    break
        if self.doc is None or self.total_pages <= 0:
            return
        target_p = max(0, min(int(page_idx), self.total_pages - 1))
        self.go_to_page(target_p)
        if snippet_hint:
            pg = self.doc[target_p]
            try:
                page_txt = pg.get_text("text") or ""
                phrase = extract_best_snippet_for_citation(page_txt, snippet_hint, max_words=5)
                if phrase:
                    rects = pg.search_for(phrase)
                    if rects:
                        self._find_matches = [(target_p, rects[0])]
                        self._find_current_idx = 0
                        self._jump_to_find_match(0)
            except Exception:
                pass
            finally:
                del pg
        self.status_label.configure(text=f"↪ AI atıfına gidildi: Sayfa {target_p + 1}")

    def append_text_to_notepad(self, text: str, heading: str = "AI Notu"):
        clean = (text or "").strip()
        if not clean:
            return
        if str(self.right_panel) not in self.paned_window.panes():
            self.toggle_right_panel()
        cur = self.note_box.get("1.0", "end-1c").rstrip()
        block = f"\n\n### {heading}\n{clean}" if cur else f"### {heading}\n{clean}"
        self.note_box.insert("end", block)
        self.note_box.see("end")
        self.right_tabs.set("Not Defteri")

    def speak_custom_text_aloud(self, text: str, label: str = "AI"):
        clean = " ".join((text or "").replace("[", " ").replace("]", " ").split()).strip()
        if not clean:
            return
        if not self._tts_bar_visible:
            self._tts_bar_visible = True
            self._sync_top_bars_visibility()
            self._populate_tts_voices_async()
        # Cümle sınırlarına göre makul parçalara böl
        raw_parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", clean) if s.strip()]
        queue = [
            {
                "page_idx": int(self.current_page),
                "lo": 0,
                "hi": 0,
                "text": part[:420],
                "page_lang": "",
                "sent_num": i,
                "page_total": len(raw_parts),
            }
            for i, part in enumerate(raw_parts[:60], start=1)
        ]
        if not queue:
            return
        self._tts_items = queue
        self._tts_cur_idx = 0
        eng = self._ensure_tts_engine()
        if hasattr(self, "btn_tts_play"):
            self.btn_tts_play.configure(text="⏸ Duraklat")
        if hasattr(self, "lbl_tts_status"):
            self.lbl_tts_status.configure(text=f"⏳ {label} seslendiriliyor...")

        def _tts_done(g):
            self._ui_dispatcher.post(self._on_tts_finished, g)
            self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        def _tts_err(g, err):
            self._ui_dispatcher.post(self._on_tts_error, g, err)
            self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        self._ui_dispatcher.begin_work()
        eng.speak_queue(
            queue,
            voice_id=self._selected_tts_voice_id(),
            rate=self._selected_tts_rate(),
            forced_lang=self._selected_tts_lang(),
            session_gen_cb=lambda g: setattr(self, "_tts_ui_gen", g),
            on_item=lambda g, idx, item: self._ui_dispatcher.post(
                lambda: self.lbl_tts_status.configure(text=f"🔊 {label} ({idx + 1}/{len(queue)})")
                if g == self._tts_ui_gen and hasattr(self, "lbl_tts_status") else None
            ),
            on_done=_tts_done,
            on_error=_tts_err,
        )

    def _on_translation_chunk(self, req_gen: int, chunk: str):
        if req_gen != self._trans_req_gen or self._translation_popup is None or not self._translation_popup.winfo_exists():
            return
        self._translation_popup.append_text(chunk)

    def _on_translation_done(self, req_gen: int, full_text: str):
        if req_gen != self._trans_req_gen or self._translation_popup is None or not self._translation_popup.winfo_exists():
            return
        if full_text.strip():
            self._translation_popup.set_final_text(full_text, status_text="✓ Hazır")
            if str(self.right_panel) in self.paned_window.panes():
                self._refresh_glossary_and_history_panel()
        else:
            self._translation_popup.set_error(
                "Model yanıt üretmeden sonlandı (boş çıktı). Model adını veya internet bağlantınızı kontrol edebilirsiniz.",
                status_badge="⚠ Boş Yanıt",
                highlight_settings=True,
            )

    def _on_translation_error(self, req_gen: int, err_msg: str, err_kind: str = "general"):
        if req_gen != self._trans_req_gen or self._translation_popup is None or not self._translation_popup.winfo_exists():
            return
        badge_map = {
            "auth": "⚠ API Anahtarı Hatası",
            "billing": "⚠ Bakiye / Kredi Yetersiz",
            "not_found": "⚠ Model / URL Bulunamadı",
            "quota": "⚠ Kota Sınırı (429)",
            "blocked": "⚠ Güvenlik Filtresi",
            "empty": "⚠ Boş Yanıt",
            "network": "⚠ Bağlantı Hatası",
        }
        need_cfg = err_kind in ("auth", "billing", "not_found")
        self._translation_popup.set_error(
            err_msg,
            status_badge=badge_map.get(err_kind, "⚠ Çeviri Hatası"),
            highlight_settings=need_cfg,
        )

    def _copy_translation_text(self, text: str):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_label.configure(text="✓ Çeviri panoya kopyalandı.")

    def _pin_translation_as_sticky(self, translated_text: str):
        if self.doc is None or not translated_text.strip() or self._trans_last_ctx is None:
            return
        ctx = self._trans_last_ctx
        page_idx = ctx["page_idx"]
        if not (0 <= page_idx < self.total_pages):
            return

        src_clean = ctx["selected_text"].strip()
        if len(src_clean) > 240:
            src_clean = src_clean[:237] + "..."
        # Tüm PDF okuyucularda kutucuk (tofu) çıkmaması için emoji yerine düz metin başlık
        note_content = f"[Yapay Zekâ Çevirisi]\n{translated_text.strip()}\n\n--- Kaynak ---\n{src_clean}"
        disp_x, disp_y = ctx.get("anchor_disp_pt", (72.0, 72.0))

        try:
            before = self._capture_pages_for_history([page_idx], include_contents=False)
            new_xref, _ = create_sticky_annot_at_pdf_point(
                self.doc,
                page_idx,
                disp_x,
                disp_y,
                self.sticky_color_key,
                content=note_content,
            )
            self._sticky_cache[new_xref] = {
                "page_idx": page_idx,
                "content": note_content,
                "theme_key": self.sticky_color_key,
            }
            after = self._capture_pages_for_history([page_idx], include_contents=False)
            self._cmd_history.record("Çeviri notu sabitleme", before, after)
            self._close_translation_popup()
            self._clear_selection()
            self._commit_page_edit(page_idx)
            self.status_label.configure(text=f"✓ Çeviri Sayfa {page_idx + 1} üzerine Yapışkan Not olarak sabitlendi (Ctrl+S ile kaydedin).")
        except Exception as e:
            messagebox.showerror("Hata", f"Çeviri yapışkan not olarak eklenemedi:\n{e}")

    def _apply_selection_markup(self, kind: str, color_rgb: tuple[float, float, float] | None = None):
        if self.doc is None:
            return
        spans = list(self._last_sel_spans) if self._last_sel_spans else (
            [self._last_sel_page_and_range] if self._last_sel_page_and_range is not None else []
        )
        if not spans:
            return
        modified_pages: list[int] = []
        before_by_page: dict[int, PageSnapshot] = {}
        try:
            for sel_page_or_idx, lo, hi in spans:
                p_entry = self._get_rendered_page_by_id(sel_page_or_idx)
                page_idx = p_entry["page_idx"] if p_entry is not None else (
                    sel_page_or_idx if 0 <= sel_page_or_idx < self.total_pages else -1
                )
                if not (0 <= page_idx < self.total_pages):
                    continue
                page = self.doc[page_idx]
                raw_text_data = self._get_cached_raw_text(page_idx, page)
                del page
                if not raw_text_data[0]:
                    continue
                lo_c = max(0, min(lo, len(raw_text_data[0]) - 1))
                hi_c = max(lo_c, min(hi, len(raw_text_data[0]) - 1))
                raw_line_rects = build_line_selection_rects(raw_text_data[0], lo_c, hi_c)
                if not raw_line_rects:
                    continue
                if page_idx not in before_by_page:
                    snaps = self._capture_pages_for_history([page_idx], include_contents=False)
                    if snaps:
                        before_by_page[page_idx] = snaps[0]
                new_xref = create_text_markup_annot(
                    self.doc, page_idx, raw_line_rects, kind, color_rgb=color_rgb
                )
                self._ink_undo_stack.append((page_idx, new_xref))
                self._invalidate_page_cache(page_idx)
                modified_pages.append(page_idx)
            if modified_pages:
                labels = {"highlight": "Vurgulama", "underline": "Altını çizme", "strikeout": "Üstünü çizme"}
                before_list = [before_by_page[p] for p in dict.fromkeys(modified_pages) if p in before_by_page]
                after_list = self._capture_pages_for_history(list(dict.fromkeys(modified_pages)), include_contents=False)
                self._cmd_history.record(labels.get(kind, "İşaretleme"), before_list, after_list)
                self._clear_selection()
                self._mark_unsaved(True)
                if len(set(modified_pages)) == 1:
                    self._refresh_single_rendered_page(modified_pages[0])
                else:
                    self.render_view()
                self._refresh_right_panel_tabs()
                self.status_label.configure(
                    text=f"✓ {labels.get(kind, 'İşaret')} eklendi (Silgi veya Ctrl+Z ile geri alınabilir)."
                )
        except Exception as e:
            messagebox.showerror("Hata", f"İşaretleme eklenemedi:\n{e}")

    def _create_sticky_at_selection(self):
        if self.doc is None:
            return
        p_entry = None
        hi = 0
        if self._last_sel_spans:
            for sp_page, _sp_lo, sp_hi in reversed(self._last_sel_spans):
                cand = self._get_rendered_page_by_id(sp_page)
                if cand is not None and cand.get("chars"):
                    p_entry = cand
                    hi = sp_hi
                    break
        if p_entry is None and self._last_sel_page_and_range is not None:
            sel_page_or_idx, _, hi = self._last_sel_page_and_range
            p_entry = self._get_rendered_page_by_id(sel_page_or_idx)
            if p_entry is None and 0 <= sel_page_or_idx < len(self._rendered_pages):
                p_entry = self._rendered_pages[sel_page_or_idx]
        if p_entry is None or not p_entry.get("chars"):
            return
        end_c = p_entry["chars"][min(hi, len(p_entry["chars"]) - 1)]
        cx, cy = end_c[2] + 6, (end_c[1] + end_c[3]) * 0.5
        root_x = int(self.canvas.winfo_rootx() + (cx - self.canvas.canvasx(0)))
        root_y = int(self.canvas.winfo_rooty() + (cy - self.canvas.canvasy(0)))
        self._clear_selection()
        self._create_new_sticky_note(p_entry, cx, cy, root_x, root_y)

    def _close_inline_text_editor(self):
        if self._inline_edit_popup is not None:
            try:
                self._inline_edit_popup.destroy()
            except Exception:
                pass
            self._inline_edit_popup = None

    def _handle_edit_text_click(self, p_idx: int, p_entry: dict, cx: float, cy: float):
        c_idx = find_nearest_char(p_entry, cx, cy)
        if c_idx is None:
            self.status_label.configure(text="Tıklanan konumda düzenlenebilir metin bulunamadı.")
            return
        chars = p_entry["chars"]
        target_line = chars[c_idx][5]
        lo = c_idx
        while lo > 0 and chars[lo - 1][5] == target_line:
            lo -= 1
        hi = c_idx
        while hi < len(chars) - 1 and chars[hi + 1][5] == target_line:
            hi += 1
        while lo < hi and chars[lo][4].isspace():
            lo += 1
        while hi > lo and chars[hi][4].isspace():
            hi -= 1
        self._last_sel_spans = [(p_entry["page_idx"], lo, hi)]
        self._last_sel_page_and_range = (p_entry["page_idx"], lo, hi)
        self._highlight_char_range(p_idx, lo, hi)
        self.selected_text = extract_selected_string(chars, lo, hi)
        self.open_inline_text_editor_for_selection()

    def open_inline_text_editor_for_selection(self):
        if self.doc is None:
            return
        spans = list(self._last_sel_spans) if self._last_sel_spans else (
            [self._last_sel_page_and_range] if self._last_sel_page_and_range is not None else []
        )
        if not spans:
            return
        p_or_idx, lo, hi = spans[0]
        p_entry = self._get_rendered_page_by_id(p_or_idx)
        page_idx = p_entry["page_idx"] if p_entry is not None else (p_or_idx if 0 <= p_or_idx < self.total_pages else -1)
        if not (0 <= page_idx < self.total_pages):
            return

        page = self.doc[page_idx]
        raw_text_data = self._get_cached_raw_text(page_idx, page)
        if not raw_text_data[0]:
            del page
            return
        lo_c = max(0, min(lo, len(raw_text_data[0]) - 1))
        hi_c = max(lo_c, min(hi, len(raw_text_data[0]) - 1))
        raw_line_rects = build_line_selection_rects(raw_text_data[0], lo_c, hi_c)
        orig_text = extract_selected_string(raw_text_data[0], lo_c, hi_c)
        if not raw_line_rects or not orig_text:
            del page
            return

        style = inspect_inline_text_style(page, raw_line_rects)
        del page

        if p_entry is not None:
            sx0, sy0, sx1, sy1 = self._get_selection_screen_box(p_entry, lo_c, min(hi_c, len(p_entry["chars"]) - 1))
        else:
            sx0, sy0, sx1, sy1 = 200, 200, 360, 220

        self._close_selection_toolbar()
        self._close_inline_text_editor()

        def on_apply(new_val: str, eff_fs: float, color_hex: str, chosen_font: str = "Arial"):
            try:
                before = self._capture_pages_for_history([page_idx], include_contents=True)
                ok = replace_pdf_text_inline(
                    self.doc,
                    page_idx,
                    raw_line_rects,
                    new_val,
                    color_hex=color_hex,
                    fontsize=eff_fs,
                    font_family=chosen_font,
                )
                self._close_inline_text_editor()
                self._clear_selection()
                if ok:
                    after = self._capture_pages_for_history([page_idx], include_contents=True)
                    self._cmd_history.record("Metin düzenleme", before, after, clear_text=True)
                    self._commit_page_edit(page_idx, clear_text=True)
                    self.status_label.configure(
                        text=f"✓ PDF metni güncellendi ({chosen_font} • Ctrl+Z ile geri alınabilir, Ctrl+S ile kaydedin)."
                    )
            except Exception as err:
                messagebox.showerror("Metin Düzenleme Hatası", f"PDF metni güncellenemedi:\n{err}")

        self._inline_edit_popup = InlineTextEditorPopup(
            self,
            sel_x0=sx0,
            sel_y0=sy0,
            sel_x1=sx1,
            sel_y1=sy1,
            original_text=orig_text,
            detected_fontsize=style["fontsize"],
            detected_color_hex=style["color_hex"],
            on_apply=on_apply,
            on_close=self._close_inline_text_editor,
            detected_font_family=style.get("font_family", "Arial"),
        )

    def _redact_current_selection(self, silent_confirm: bool = False):
        """Seçili metin satırlarını altındaki PDF verileriyle birlikte kalıcı olarak sansürler (Ctrl+Z destekli)."""
        if self.doc is None:
            return
        spans = list(self._last_sel_spans) if self._last_sel_spans else (
            [self._last_sel_page_and_range] if self._last_sel_page_and_range is not None else []
        )
        if not spans:
            return

        rects_by_page: dict[int, list[tuple[float, float, float, float]]] = {}
        for sel_p, lo, hi in spans:
            pe = self._get_rendered_page_by_id(sel_p)
            page_idx = pe["page_idx"] if pe is not None else (sel_p if 0 <= sel_p < self.total_pages else -1)
            if not (0 <= page_idx < self.total_pages):
                continue
            pg = self.doc[page_idx]
            raw_txt = self._get_cached_raw_text(page_idx, pg)
            del pg
            if not raw_txt[0]:
                continue
            lo_c = max(0, min(lo, len(raw_txt[0]) - 1))
            hi_c = max(lo_c, min(hi, len(raw_txt[0]) - 1))
            line_rects = build_line_selection_rects(raw_txt[0], lo_c, hi_c)
            if line_rects:
                rects_by_page.setdefault(page_idx, []).extend(line_rects)

        if not rects_by_page:
            return
        if not silent_confirm:
            ok = messagebox.askyesno(
                "Kalıcı Sansürleme Onayı",
                "Seçili metin kalıcı olarak sansürlenip altındaki gerçek PDF metin katmanı yok edilecektir.\n\nDevam edilsin mi?",
            )
            if not ok:
                return

        self._close_selection_toolbar()
        pages_order = list(rects_by_page.keys())
        before = self._capture_pages_for_history(pages_order, include_contents=True)
        total_cnt = 0
        for p_idx, r_list in rects_by_page.items():
            total_cnt += redact_pdf_regions(self.doc, p_idx, r_list, fill_rgb=(0.0, 0.0, 0.0))
        if total_cnt > 0:
            after = self._capture_pages_for_history(pages_order, include_contents=True)
            self._cmd_history.record("Metin sansürleme", before, after, clear_text=True)
            self._clear_selection()
            for p_idx in pages_order:
                self._invalidate_page_cache(p_idx, clear_text=True)
            self._mark_unsaved(True)
            if len(pages_order) == 1:
                self._refresh_single_rendered_page(pages_order[0])
            else:
                self.render_view()
            self._refresh_right_panel_tabs()
            self.status_label.configure(
                text="✓ Seçili metin kalıcı olarak sansürlendi (Ctrl+S ile kaydedin veya Ctrl+Z ile geri alın)."
            )

    def _copy_selected_text(self, _event=None):
        if self.selected_text:
            self.clipboard_clear()
            self.clipboard_append(self.selected_text)
            self.status_label.configure(text="✓ Seçili metin panoya kopyalandı.")

    def _clear_selection(self):
        self._stop_sel_autoscroll()
        self._cancel_sel_drag_job()
        self._close_selection_toolbar()
        self.canvas.delete("sel_overlay")
        self._sel_overlay_photo = None
        self._sel_overlay_photos.clear()
        self._drawn_sel_sig = None
        self._last_sel_range = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self.selected_text = ""

    def _build_context_menu(self):
        self.ctx_menu = tk.Menu(self, tearoff=0, font=(FONT_FAMILY, 10))
        self.ctx_menu.add_command(label="Yapay Zekâ ile Çevir (Ctrl+T)", command=self.translate_current_selection)
        self.ctx_menu.add_command(label="Metni Doğrudan Düzenle", command=self.open_inline_text_editor_for_selection)
        self.ctx_menu.add_command(label="Kopyala (Ctrl+C)", command=self._copy_selected_text)
        self.ctx_menu.add_command(label="Seçimi Temizle", command=self._clear_selection)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Metin Kutusu Moduna Geç", command=lambda: self.set_interaction_mode("freetext"))
        self.ctx_menu.add_command(label="Yapışkan Not Moduna Geç", command=lambda: self.set_interaction_mode("sticky"))
        self.ctx_menu.add_command(label="Kalem Moduna Geç", command=lambda: self.set_interaction_mode("pen"))
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Sayfayı 90° Sağa Döndür", command=self.rotate_current_view)
        self.ctx_menu.add_command(label="Bu Sayfada Metin Tanı (Windows OCR)", command=lambda: self.run_reader_ocr(all_pages=False))
        self.ctx_menu.add_command(label="🔊 Sesli Oku (Seçimden İtibaren)", command=lambda: self.open_read_aloud_bar(auto_start=True))
        self.ctx_menu.add_command(label="📊 Tablo Alanı Seç → Excel'e Aktar", command=self.start_table_crop_mode)
        self.ctx_menu.add_command(label="✍ El Yazısı Alanı Seç → Metne Çevir (AI)", command=self.start_handwriting_crop_mode)
        self.ctx_menu.add_command(label="Tam Ekran (F11)", command=self.toggle_fullscreen)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="↩ Bağlantıdan Geri Dön (Alt+Sol)", command=self._navigate_back_link)
        self._ctx_back_idx = self.ctx_menu.index("end")

    def _cancel_active_ocr(self):
        self._ocr_gen += 1
        self._ocr_running = False
        if self._ocr_apply_job is not None:
            try:
                self.after_cancel(self._ocr_apply_job)
            except Exception:
                pass
            self._ocr_apply_job = None
        if self._ocr_cancel_event is not None:
            trigger_cancel_event(self._ocr_cancel_event)
            self._ocr_cancel_event = None

    def run_reader_ocr(
        self,
        all_pages: bool = False,
        export_txt: bool = False,
        out_txt_path: str | None = None,
        silent_dialog: bool = False,
    ):
        if self.doc is None or self.total_pages == 0:
            return
        if self._ocr_running:
            self.status_label.configure(text="Windows OCR taraması devam ediyor (İptal etmek için ESC tuşuna basabilirsiniz)...")
            return

        txt_target = out_txt_path
        target_pages: list[int] | None = None
        only_missing = False

        if export_txt:
            target_pages = None
            if not txt_target:
                base_stem = os.path.splitext(os.path.basename(self.doc_path or "belge"))[0]
                txt_target = filedialog.asksaveasfilename(
                    title="OCR Metin Çıktısını (.txt) Kaydet",
                    defaultextension=".txt",
                    initialdir=os.path.dirname(self.doc_path) if self.doc_path else os.path.expanduser("~"),
                    initialfile=f"{base_stem}_ocr.txt",
                    filetypes=[("Metin Dosyası", "*.txt")],
                )
                if not txt_target:
                    return
        elif not all_pages:
            target_pages = [self.current_page]
            pg = self.doc[self.current_page]
            has_txt = bool(pg.get_text("text").strip())
            del pg
            if has_txt and not silent_dialog:
                ok = messagebox.askyesno(
                    "Sayfada Metin Mevcut",
                    f"Sayfa {self.current_page + 1} zaten seçilebilir metin içeriyor.\n\n"
                    "Windows yerleşik OCR metin katmanı yine de eklensin mi?",
                )
                if not ok:
                    return
        else:
            # Büyük belgelerde UI iş parçacığını kilitlememek için hızlı örnekleme yap; tam taramayı worker'a bırak
            probe_limit = min(self.total_pages, 30)
            sample_missing = False
            for p_i in range(probe_limit):
                pg = self.doc[p_i]
                empty_p = not has_meaningful_page_text(pg)
                del pg
                if empty_p:
                    sample_missing = True
                    break

            if not sample_missing and self.total_pages <= probe_limit:
                if not silent_dialog and not messagebox.askyesno(
                    "Metin Mevcut",
                    "Belgenin tüm sayfalarında zaten seçilebilir metin bulundu.\n"
                    "Tüm sayfalara yeniden Windows OCR uygulanmasını istiyor musunuz?",
                ):
                    return
                target_pages = None
                only_missing = False
            else:
                target_pages = None
                only_missing = True

        self._cancel_active_ocr()
        gen = self._ocr_gen
        tab_id = self._active_tab_id
        cancel_ev = threading.Event()
        self._ocr_cancel_event = cancel_ev
        self._ocr_running = True

        # Sıfır kopya optimizasyonu: Belgede kaydedilmemiş anotasyon yoksa diski doğrudan arka planda aç (0 MB RAM, 0 ms UI)
        src_pdf_path: str | None = None
        src_pdf_bytes: bytes | None = None
        index_remap: list[int] | None = None

        if not self.has_unsaved_annots and self.doc_path and os.path.isfile(self.doc_path):
            src_pdf_path = self.doc_path
        elif target_pages is not None and len(target_pages) <= 4:
            # Sadece hedeflenen 1-4 sayfayı küçük bir alt belge olarak kopyala (tüm kitabı belleğe serileştirme!)
            with pymupdf.open() as sub_doc:
                for p_i in target_pages:
                    sub_doc.insert_pdf(self.doc, from_page=p_i, to_page=p_i)
                src_pdf_bytes = sub_doc.tobytes(garbage=0)
            index_remap = list(target_pages)
            target_pages = list(range(len(index_remap)))
        else:
            src_pdf_bytes = self.doc.tobytes(garbage=0)

        fast_langs = get_cached_ocr_languages_fast()
        lang_hint = fast_langs[0] if fast_langs else None
        doc_pw = self._doc_password
        if index_remap is not None and len(index_remap) == 1:
            page_desc = f"Sayfa {index_remap[0] + 1}"
        elif target_pages is not None and len(target_pages) == 1:
            page_desc = f"Sayfa {target_pages[0] + 1}"
        elif target_pages is not None:
            page_desc = f"{len(target_pages)} sayfa"
        else:
            page_desc = f"{self.total_pages} sayfa"

        self.status_label.configure(text=f"🔍 Windows OCR taranıyor ({page_desc} • ESC ile iptal)...")
        self._ui_dispatcher.begin_work()

        def worker():
            last_prog_ts = 0.0

            def _throttled_prog(_fr: float, msg: str):
                nonlocal last_prog_ts
                now = time.monotonic()
                if now - last_prog_ts >= 0.065:
                    last_prog_ts = now
                    self._ui_dispatcher.post(self._on_reader_ocr_progress, gen, msg)

            try:
                results = ocr_pdf_source_pages(
                    pdf_path=src_pdf_path,
                    pdf_bytes=src_pdf_bytes,
                    page_indices=target_pages,
                    only_missing_text=only_missing,
                    lang_tag=lang_hint,
                    dpi=220,
                    progress_cb=_throttled_prog,
                    cancel_event=cancel_ev,
                    password=doc_pw,
                )
                if index_remap is not None:
                    results = [(index_remap[sub_i], data) for sub_i, data in results if 0 <= sub_i < len(index_remap)]
                self._ui_dispatcher.post(
                    self._on_reader_ocr_done, gen, tab_id, results, export_txt, txt_target, silent_dialog
                )
            except Exception as err:
                self._ui_dispatcher.post(self._on_reader_ocr_error, gen, str(err), silent_dialog)
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_reader_ocr_progress(self, gen: int, msg: str):
        if gen == self._ocr_gen:
            self.status_label.configure(text=f"🔍 {msg}")

    def _on_reader_ocr_done(
        self,
        gen: int,
        tab_id: str | None,
        page_results: list[tuple[int, dict]],
        export_txt: bool,
        txt_target: str | None,
        silent_dialog: bool = False,
    ):
        if gen != self._ocr_gen or self.doc is None or tab_id != self._active_tab_id:
            return
        self._ocr_cancel_event = None

        if export_txt and txt_target:
            self._ocr_running = False
            chunks: list[str] = []
            w_cnt = 0
            for p_idx, r in page_results:
                txt = (r.get("text") or "").strip()
                w_cnt += sum(len(ln.get("words") or ()) for ln in r.get("lines") or ())
                chunks.append(f"--- Sayfa {p_idx + 1} ---\n{txt}" if len(page_results) > 1 else txt)
            with open(txt_target, "w", encoding="utf-8") as f:
                f.write("\n\n".join(chunks).strip() + "\n")
            msg = f"✓ OCR metni dışa aktarıldı (~{w_cnt} kelime): {os.path.basename(txt_target)}"
            self.status_label.configure(text=msg)
            if not silent_dialog:
                messagebox.showinfo("OCR Tamamlandı", f"{w_cnt} kelime metne dönüştürüldü ve kaydedildi:\n{txt_target}")
            return

        target_idxs = [p_i for p_i, d in page_results if d.get("lines")]
        before_ocr = self._capture_pages_for_history(target_idxs, include_contents=True)

        # Küçük sayfa gruplarını anında uygula; çok sayfalı kitaplarda arayüzü hiç dondurmadan dilimli uygula
        if len(page_results) <= 8:
            upd_pages, w_cnt = apply_ocr_results_to_pdf_doc(self.doc, page_results)
            self._finish_reader_ocr_injection(page_results, upd_pages, w_cnt, before_ocr=before_ocr, target_idxs=target_idxs)
            return

        state = {"pos": 0, "upd": 0, "words": 0}
        total_items = len(page_results)
        slice_size = 6

        def _apply_slice():
            self._ocr_apply_job = None
            if gen != self._ocr_gen or self.doc is None or tab_id != self._active_tab_id:
                return
            s = state["pos"]
            chunk = page_results[s : s + slice_size]
            u_c, w_c = apply_ocr_results_to_pdf_doc(self.doc, chunk)
            state["upd"] += u_c
            state["words"] += w_c
            state["pos"] = s + len(chunk)
            if state["pos"] < total_items:
                self.status_label.configure(
                    text=f"🔍 Metin katmanı belgeye işleniyor: {state['pos']} / {total_items} sayfa..."
                )
                self._ocr_apply_job = self.after(6, _apply_slice)
            else:
                self._finish_reader_ocr_injection(
                    page_results, state["upd"], state["words"], before_ocr=before_ocr, target_idxs=target_idxs
                )

        _apply_slice()

    def _finish_reader_ocr_injection(
        self,
        page_results: list[tuple[int, dict]],
        upd_pages: int,
        w_cnt: int,
        *,
        before_ocr=None,
        target_idxs: list[int] | None = None,
    ):
        self._ocr_running = False
        if w_cnt > 0:
            if before_ocr and target_idxs:
                after_ocr = self._capture_pages_for_history(target_idxs, include_contents=True)
                self._cmd_history.record(f"OCR ({upd_pages} sayfa)", before_ocr, after_ocr, clear_text=True)
            for p_idx, ocr_d in page_results:
                if ocr_d.get("lines"):
                    self._invalidate_page_cache(p_idx, clear_text=True)
            self._mark_unsaved(True)
            self.render_view()
            self.status_label.configure(
                text=f"✓ Windows OCR tamamlandı: {upd_pages} sayfaya {w_cnt} kelime eklendi (Artık seçebilir, arayabilir ve Ctrl+S ile kaydedebilirsiniz)."
            )
        else:
            self.status_label.configure(text="Windows OCR taraması tamamlandı ancak sayfada tanınabilir metin bulunamadı.")

    def _on_reader_ocr_error(self, gen: int, err_msg: str, silent_dialog: bool = False):
        if gen != self._ocr_gen:
            return
        self._ocr_running = False
        self._ocr_cancel_event = None
        self.status_label.configure(text="Windows OCR işlemi tamamlanamadı.")
        if not silent_dialog:
            messagebox.showerror("OCR Hatası", f"Windows yerleşik OCR çalıştırılamadı:\n{err_msg}")

    def _show_context_menu(self, event):
        if self.interaction_mode == "measure" and getattr(self, "_active_measure", None) is not None:
            self._finish_active_measure()
            return
        state = "normal" if self.selected_text else "disabled"
        self.ctx_menu.entryconfigure(0, state=state)
        self.ctx_menu.entryconfigure(1, state=state)
        self.ctx_menu.entryconfigure(2, state=state)
        if getattr(self, "_ctx_back_idx", None) is not None:
            self.ctx_menu.entryconfigure(self._ctx_back_idx, state="normal" if self._nav_history else "disabled")
        self.ctx_menu.tk_popup(event.x_root, event.y_root)

    # ======================== 12. ARAMA (CTRL+F), GEZİNTİ & KISAYOL KORUMASI ========================
    @staticmethod
    def _search_single_page(page: pymupdf.Page, q: str, match_case: bool) -> list[pymupdf.Rect]:
        hits = page.search_for(q)
        if not hits:
            return []
        if match_case:
            filtered = []
            for rect in hits:
                txt = " ".join(page.get_textbox(rect + (-1, -1, 1, 1)).split())
                if q in txt:
                    filtered.append(rect)
            return filtered
        return list(hits)

    def _run_document_search(self, query: str, match_case: bool = False, jump_first: bool = True):
        self._find_gen += 1
        gen = self._find_gen
        self._find_matches.clear()
        self._find_current_idx = -1
        self.canvas.delete("find_highlight")

        q = (query or "").strip()
        if not q or self.doc is None:
            self.find_bar.set_match_status(0, 0, not_found=False)
            return

        has_any_text = False
        sync_deadline = time.perf_counter() + 0.018
        next_async_page = self.total_pages

        for p_idx in range(self.total_pages):
            page = self.doc[p_idx]
            if not has_any_text and p_idx < 8 and page.get_text("text").strip():
                has_any_text = True
            hits = self._search_single_page(page, q, match_case)
            del page
            if hits:
                has_any_text = True
                for rect in hits:
                    self._find_matches.append((p_idx, rect))
            # Küçük belgeleri (<20 sayfa) veya 18 ms altındaki aramaları anında bitir;
            # büyük belgelerde ana iş parçacığını kilitlememek için kalan sayfaları arka plana devret
            if p_idx >= 19 and (p_idx + 1) < self.total_pages and self.doc_path and time.perf_counter() >= sync_deadline:
                next_async_page = p_idx + 1
                break

        jumped = False
        if self._find_matches:
            if jump_first:
                target_idx = 0
                for idx, (p_idx, _) in enumerate(self._find_matches):
                    if p_idx >= self.current_page:
                        target_idx = idx
                        break
                self._find_current_idx = target_idx
                self._jump_to_find_match(target_idx)
                jumped = True
            else:
                self._find_current_idx = 0
                self.find_bar.set_match_status(0, len(self._find_matches))
                self._render_find_highlights()

        if next_async_page >= self.total_pages:
            if not self._find_matches:
                if not has_any_text:
                    self.find_bar.set_match_status(0, 0, custom_text="Metin katmanı yok")
                    self.status_label.configure(text="Bu PDF taranmış görsel içeriyor olabilir (metin katmanı bulunamadı).")
                else:
                    self.find_bar.set_match_status(0, 0, not_found=True)
            return

        if not self._find_matches:
            self.find_bar.set_match_status(0, 0, custom_text="Aranıyor...")

        doc_path = self.doc_path
        doc_pw = self._doc_password
        total_pages = self.total_pages
        self._ui_dispatcher.begin_work()

        def search_worker():
            bg_doc = None
            bg_has_text = has_any_text
            batch: list[tuple[int, pymupdf.Rect]] = []
            try:
                bg_doc = pymupdf.open(doc_path)
                if bg_doc.needs_pass and doc_pw:
                    bg_doc.authenticate(doc_pw)
                n_pg = min(total_pages, bg_doc.page_count)
                for p_i in range(next_async_page, n_pg):
                    if gen != self._find_gen:
                        return
                    pg = bg_doc[p_i]
                    hits = self._search_single_page(pg, q, match_case)
                    if hits:
                        bg_has_text = True
                        for r in hits:
                            batch.append((p_i, r))
                    del pg
                    if len(batch) >= 24:
                        chunk = list(batch)
                        batch.clear()
                        self._ui_dispatcher.post(self._on_async_find_batch, gen, chunk, jump_first, False, bg_has_text)
                if gen == self._find_gen:
                    self._ui_dispatcher.post(self._on_async_find_batch, gen, list(batch), jump_first, True, bg_has_text)
            except Exception:
                if gen == self._find_gen:
                    self._ui_dispatcher.post(self._on_async_find_batch, gen, list(batch), jump_first, True, bg_has_text)
            finally:
                if bg_doc is not None:
                    try:
                        bg_doc.close()
                    except Exception:
                        pass
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        self._find_jumped_initial = jumped
        threading.Thread(target=search_worker, daemon=True).start()

    def _on_async_find_batch(
        self,
        gen: int,
        new_hits: list[tuple[int, pymupdf.Rect]],
        jump_first: bool,
        is_done: bool,
        has_any_text: bool,
    ):
        if gen != self._find_gen or not self.winfo_exists():
            return
        if new_hits:
            self._find_matches.extend(new_hits)
            if self._find_current_idx < 0:
                target_idx = 0
                for idx, (p_idx, _) in enumerate(self._find_matches):
                    if p_idx >= self.current_page:
                        target_idx = idx
                        break
                self._find_current_idx = target_idx
                if jump_first and not getattr(self, "_find_jumped_initial", False):
                    self._find_jumped_initial = True
                    self._jump_to_find_match(target_idx)
                    return
            self.find_bar.set_match_status(max(0, self._find_current_idx), len(self._find_matches))
            self._render_find_highlights()

        if is_done and not self._find_matches:
            if not has_any_text:
                self.find_bar.set_match_status(0, 0, custom_text="Metin katmanı yok")
                self.status_label.configure(text="Bu PDF taranmış görsel içeriyor olabilir (metin katmanı bulunamadı).")
            else:
                self.find_bar.set_match_status(0, 0, not_found=True)

    def _find_next_match(self):
        if not self._find_matches:
            return
        self._find_current_idx = (self._find_current_idx + 1) % len(self._find_matches)
        self._jump_to_find_match(self._find_current_idx)

    def _find_prev_match(self):
        if not self._find_matches:
            return
        self._find_current_idx = (self._find_current_idx - 1) % len(self._find_matches)
        self._jump_to_find_match(self._find_current_idx)

    def _jump_to_find_match(self, match_idx: int):
        if not (0 <= match_idx < len(self._find_matches)):
            return
        page_idx, rect = self._find_matches[match_idx]
        self.find_bar.set_match_status(match_idx, len(self._find_matches))
        if page_idx != self.current_page or self.view_mode == "continuous":
            self.go_to_page(page_idx)

        # Eşleşme kutusunu görünüm ortasına kaydır
        for p_entry in self._rendered_pages:
            if p_entry["page_idx"] == page_idx:
                full_mat = p_entry.get("full_mat")
                if full_mat is None:
                    page = self.doc[page_idx]
                    full_mat = page.rotation_matrix * p_entry["pix_mat"]
                    del page
                r_px = rect * full_mat
                cy = p_entry["y"] + (r_px.y0 + r_px.y1) * 0.5
                sr = self.canvas.cget("scrollregion")
                if sr:
                    parts = [float(v) for v in str(sr).split()]
                    if len(parts) == 4:
                        total_h = max(1.0, parts[3] - parts[1])
                        canv_h = max(120, self.canvas.winfo_height())
                        if self.view_mode == "continuous" or total_h > canv_h:
                            self.canvas.yview_moveto(max(0.0, (cy - canv_h * 0.4) / total_h))
                            if self.view_mode == "continuous":
                                self._sync_continuous_visible_pages(force=False)
                break

        self._render_find_highlights()

    def _render_find_highlights(self):
        self.canvas.delete("find_highlight")
        if not self._find_matches or self.doc is None:
            return

        by_page: dict[int, list[tuple[int, pymupdf.Rect]]] = {}
        for idx, (p_idx, rect) in enumerate(self._find_matches):
            by_page.setdefault(p_idx, []).append((idx, rect))

        for p_entry in self._rendered_pages:
            p_idx = p_entry["page_idx"]
            page_hits = by_page.get(p_idx)
            if not page_hits:
                continue
            full_mat = p_entry.get("full_mat")
            if full_mat is None:
                page = self.doc[p_idx]
                full_mat = page.rotation_matrix * p_entry["pix_mat"]
                del page
            ox, oy = p_entry["x"], p_entry["y"]
            for m_idx, rect in page_hits:
                r_px = rect * full_mat
                is_cur = m_idx == self._find_current_idx
                self.canvas.create_rectangle(
                    ox + r_px.x0 - 2,
                    oy + r_px.y0 - 2,
                    ox + r_px.x1 + 2,
                    oy + r_px.y1 + 2,
                    outline="#EA580C" if is_cur else "#D97706",
                    width=2 if is_cur else 1,
                    fill="#FACC15" if is_cur else "#FEF08A",
                    stipple="gray50",
                    tags="find_highlight",
                )

    def _is_typing_in_input(self) -> bool:
        w = self.focus_get()
        return w is not None and isinstance(w, (tk.Text, tk.Entry))

    def go_to_page(self, page_num: int):
        if self.doc is None:
            return
        if 0 <= page_num < self.total_pages:
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_selection_toolbar()
            self._close_translation_popup()
            self.current_page = page_num
            if self.view_mode == "continuous" and len(self._continuous_layout) == self.total_pages:
                target_box = self._continuous_layout[page_num]
                self.canvas.yview_moveto(max(0.0, (target_box["y"] - 16) / max(1.0, self._continuous_total_h)))
                self._sync_continuous_visible_pages(force=False)
                self.current_page = page_num
                self._update_page_indicator(page_num)
            else:
                self.render_view()
                self.canvas.yview_moveto(0)
            if hasattr(self, "_schedule_session_save"):
                self._schedule_session_save()

    def next_page(self):
        if self.doc is None:
            return
        step = 2 if self.view_mode == "double" else 1
        if self.current_page + step < self.total_pages:
            self.go_to_page(self.current_page + step)

    def prev_page(self):
        if self.doc is None:
            return
        step = 2 if self.view_mode == "double" else 1
        if self.current_page - step >= 0:
            self.go_to_page(self.current_page - step)

    def _on_page_entry_submit(self, _event=None):
        val = self.entry_page.get().strip()
        if val.isdigit():
            self.go_to_page(int(val) - 1)
            self.canvas.focus_set()

    def _on_space_press(self, _event=None):
        if not self._is_typing_in_input() and not self._space_pan_down:
            self._space_pan_down = True
            self._restore_mode_cursor()

    def _on_space_release(self, _event=None):
        if self._space_pan_down:
            self._space_pan_down = False
            self._restore_mode_cursor()

    def _focus_page_entry(self):
        self.entry_page.focus_set()
        self.entry_page.select_range(0, "end")

    def _scroll_vertical_units(self, units: int):
        if self.view_mode == "continuous":
            self.canvas.yview_scroll(units, "units")
            self._schedule_continuous_sync()
        else:
            self.canvas.yview_scroll(units, "units")

    def _bind_shortcuts(self):
        def _bind_ctrl(letter: str, fn):
            self.bind(f"<Control-{letter.lower()}>", lambda _e: fn())
            self.bind(f"<Control-{letter.upper()}>", lambda _e: fn())

        _bind_ctrl("o", self.open_pdf_dialog)
        _bind_ctrl("s", self.save_pdf_inplace)
        _bind_ctrl("p", self.open_print_dialog)
        self.bind("<Control-Shift-S>", lambda _e: self.save_pdf_as())
        self.bind("<Control-Shift-s>", lambda _e: self.save_pdf_as())
        _bind_ctrl("f", self.open_find_bar)
        _bind_ctrl("t", self.translate_current_selection)
        self.bind("<Control-Shift-H>", lambda _e: self.start_handwriting_crop_mode())
        self.bind("<Control-Shift-h>", lambda _e: self.start_handwriting_crop_mode())
        self.bind("<Control-Shift-D>", lambda _e: self.open_pdf_compare_dialog())
        self.bind("<Control-Shift-d>", lambda _e: self.open_pdf_compare_dialog())
        _bind_ctrl("d", self.cycle_reading_theme)
        _bind_ctrl("g", self._focus_page_entry)
        self.bind("<Control-0>", lambda _e: self.set_fit_to_page())
        _bind_ctrl("c", lambda: self._copy_selected_text() if not self._is_typing_in_input() else None)
        _bind_ctrl("z", lambda: self.undo() if not self._is_typing_in_input() else None)
        _bind_ctrl("y", lambda: self.redo() if not self._is_typing_in_input() else None)
        self.bind("<Control-Shift-Z>", lambda _e: self.redo() if not self._is_typing_in_input() else None)
        self.bind("<Control-Shift-z>", lambda _e: self.redo() if not self._is_typing_in_input() else None)

        self.bind("<Right>", lambda _e: self.next_page() if not self._is_typing_in_input() else None)
        self.bind("<Left>", lambda _e: self.prev_page() if not self._is_typing_in_input() else None)
        self.bind("<Alt-Left>", self._navigate_back_link)
        self.bind("<Next>", lambda _e: self.next_page() if not self._is_typing_in_input() else None)
        self.bind("<Prior>", lambda _e: self.prev_page() if not self._is_typing_in_input() else None)
        self.bind("<Home>", lambda _e: self.go_to_page(0) if not self._is_typing_in_input() else None)
        self.bind("<End>", lambda _e: self.go_to_page(max(0, self.total_pages - 1)) if not self._is_typing_in_input() else None)
        self.bind("<Down>", lambda _e: self._scroll_vertical_units(2) if not self._is_typing_in_input() else None)
        self.bind("<Up>", lambda _e: self._scroll_vertical_units(-2) if not self._is_typing_in_input() else None)
        # Vim / SumatraPDF standardı: j = sonraki sayfa, k = önceki sayfa
        self.bind("j", lambda _e: self.next_page() if not self._is_typing_in_input() else None)
        self.bind("k", lambda _e: self.prev_page() if not self._is_typing_in_input() else None)
        self.bind("<KeyPress-space>", self._on_space_press)
        self.bind("<KeyRelease-space>", self._on_space_release)

        self.bind("<F4>", lambda _e: self.toggle_left_sidebar())
        self.bind("<F8>", lambda _e: self.toggle_right_panel())
        self.bind("<F11>", lambda _e: self.toggle_fullscreen())
        self.bind("<Control-F1>", lambda _e: self.toggle_ribbon_pinned())
        self.bind("<Escape>", self._on_escape_key)
        self.bind("<Return>", self._on_global_return_key)
        self.bind("<Delete>", lambda _e: self.delete_selected_stamp() if not self._is_typing_in_input() else None)
        self.bind("<BackSpace>", lambda _e: self.delete_selected_stamp() if not self._is_typing_in_input() else None)
        self.bind("<Control-plus>", lambda _e: self.zoom_in())
        self.bind("<Control-equal>", lambda _e: self.zoom_in())
        self.bind("<Control-minus>", lambda _e: self.zoom_out())
        self.bind("<Motion>", self._on_fullscreen_motion, add="+")

        self.canvas.bind("<MouseWheel>", self._on_canvas_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._on_canvas_wheel(type("Ev", (), {"delta": 120, "state": getattr(e, "state", 0), "x": e.x, "y": e.y})()))
        self.canvas.bind("<Button-5>", lambda e: self._on_canvas_wheel(type("Ev", (), {"delta": -120, "state": getattr(e, "state", 0), "x": e.x, "y": e.y})()))

    def _on_global_return_key(self, _event=None):
        if self._is_typing_in_input():
            return
        if self.interaction_mode == "measure" and getattr(self, "_active_measure", None) is not None:
            self._finish_active_measure()

    def _on_escape_key(self, _event=None):
        if getattr(self, "_file_menu_open", False):
            self.close_file_menu()
        elif getattr(self, "_ribbon_flyout_open", False):
            self._hide_ribbon_flyout()
        elif getattr(self, "_active_crop_box", None) is not None:
            self._active_crop_box = None
            self.canvas.delete("active_crop_preview")
            self.set_interaction_mode("select")
        elif getattr(self, "_active_measure", None) is not None:
            self._active_measure = None
            self.canvas.delete("active_measure_preview")
        elif self._translation_popup is not None:
            self._close_translation_popup()
        elif self._inline_edit_popup is not None:
            self._close_inline_text_editor()
        elif getattr(self, "_widget_popup", None) is not None:
            self._close_widget_editor()
        elif getattr(self, "_snapshot_toast", None) is not None:
            self._close_snapshot_toast()
        elif self._freetext_popup is not None:
            self._close_freetext_editor()
        elif self._sticky_popup is not None:
            self._close_sticky_popup()
        elif self._find_bar_visible:
            self.close_find_bar()
        elif self._selection_toolbar is not None or self.selected_text:
            self._clear_selection()
        elif self.interaction_mode in ("pen", "shape") and self.pen_eraser_mode:
            self.toggle_pen_eraser()
        elif self.interaction_mode != "select":
            self.set_interaction_mode("select")
        elif self._ocr_running:
            self._cancel_active_ocr()
            self.status_label.configure(text="Windows OCR taraması iptal edildi.")
        elif self.is_fullscreen:
            self.toggle_fullscreen()

    def _on_canvas_wheel(self, event):
        delta = getattr(event, "delta", 0)
        if not delta:
            return
        state = getattr(event, "state", 0)
        if state & 0x0004:
            anchor = (getattr(event, "x", 200), getattr(event, "y", 200))
            if delta > 0:
                self.zoom_in(anchor_screen=anchor)
            else:
                self.zoom_out(anchor_screen=anchor)
            return

        # Windows hassas dokunmatik yüzey (precision touchpad) küçük delta'larını biriktir
        self._wheel_accum += delta
        if state & 0x0001:
            steps = int(self._wheel_accum / 60)
            if steps != 0:
                self._wheel_accum -= steps * 60
                self.canvas.xview_scroll(-steps, "units")
            return

        if self.view_mode == "continuous":
            steps = int(self._wheel_accum / 60)
            if steps != 0:
                self._wheel_accum -= steps * 60
                self.canvas.yview_scroll(-steps, "units")
                if self._sel_start_info is not None and self.interaction_mode == "select":
                    self._sync_continuous_visible_pages(force=False)
                    cx = self.canvas.canvasx(getattr(event, "x", 0))
                    cy = self.canvas.canvasy(getattr(event, "y", 0))
                    hit = self._find_drag_target_char(cx, cy)
                    if hit is not None:
                        p0, c0 = self._sel_start_info
                        spans = compute_selection_spans(p0, c0, hit[0], hit[1], self._page_raw_char_count)
                        if spans and spans != self._last_sel_spans:
                            self._last_sel_spans = spans
                            self._last_sel_page_and_range = spans[0]
                            self._highlight_selection_spans(spans)
                else:
                    self._schedule_continuous_sync()
            return

        steps = int(self._wheel_accum / 90)
        if steps == 0:
            return
        self._wheel_accum -= steps * 90
        yview = self.canvas.yview()
        now = time.monotonic()
        if steps < 0:
            if yview[1] >= 0.98:
                if now - self._last_wheel_flip_ts >= 0.26:
                    self._last_wheel_flip_ts = now
                    self._wheel_accum = 0.0
                    self.next_page()
            else:
                self.canvas.yview_scroll(-steps, "units")
        else:
            if yview[0] <= 0.02:
                if now - self._last_wheel_flip_ts >= 0.26:
                    self._last_wheel_flip_ts = now
                    self._wheel_accum = 0.0
                    self.prev_page()
            else:
                self.canvas.yview_scroll(-steps, "units")

    def open_pdf_tools_window(self, auto_ask: bool = True):
        from pdf_editor.ui.tools.window import PDFToolsWindow

        existing = self.tools_window
        if existing is not None and existing.winfo_exists():
            if (
                existing.state() == "withdrawn"
                and getattr(existing, "_theme_key", None) != getattr(self, "app_ui_theme", "cream")
                and not existing._has_background_work()
            ):
                existing.shutdown_destroy()
                self.tools_window = None

        created_new = self.tools_window is None or not self.tools_window.winfo_exists()
        if created_new:
            self.tools_window = PDFToolsWindow(self)
        win = self.tools_window
        win.bring_to_front()

        active_path = (
            self.doc_path
            if (self.doc is not None and self.doc_path and os.path.isfile(self.doc_path))
            else None
        )
        grid_tab = getattr(win, "grid_tab", None)
        if active_path and grid_tab is not None and not grid_tab.is_loading_grid:
            cur_grid_path = grid_tab.grid_file_path
            if not cur_grid_path:
                grid_tab.load_pdf_from_path(active_path, password=self._doc_password)
                win.tabview.set(TAB_GRID_TITLE)
                win.active_tab_name = TAB_GRID_TITLE
                win.bring_to_front()
            elif not is_same_path(cur_grid_path, active_path) and auto_ask:
                ok = messagebox.askyesno(
                    "Aktif PDF'i Yükle",
                    f"Okuyucuda açık olan '{os.path.basename(active_path)}' belgesi "
                    "'Görsel Sayfa Düzenle' sekmesinde açılsın mı?",
                    parent=win,
                )
                if ok and win.winfo_exists():
                    grid_tab.load_pdf_from_path(active_path, password=self._doc_password)
                    win.tabview.set(TAB_GRID_TITLE)
                    win.active_tab_name = TAB_GRID_TITLE
                win.bring_to_front()

    def open_pdf_security_tool(self, mode: str | None = None):
        self.open_pdf_tools_window(auto_ask=False)
        win = self.tools_window
        if win is None or not win.winfo_exists():
            return
        sec_tab = win.security_tab
        win.tabview.set(TAB_SECURITY_TITLE)
        win.active_tab_name = TAB_SECURITY_TITLE
        active_path = (
            self.doc_path
            if (self.doc is not None and self.doc_path and os.path.isfile(self.doc_path))
            else None
        )
        if active_path and not sec_tab.is_working:
            if not sec_tab.selected_path or not is_same_path(sec_tab.selected_path, active_path):
                sec_tab.load_pdf_from_path(active_path, password=self._doc_password)
        if mode in ("encrypt", "decrypt"):
            sec_tab.set_mode(mode)
        win.bring_to_front()
        return sec_tab

    def open_pdf_compare_dialog(self):
        existing = getattr(self, "_compare_dialog", None)
        if existing is not None and existing.winfo_exists():
            try:
                existing.lift()
                existing.focus_force()
            except Exception:
                pass
            return existing

        path_a = (
            self.doc_path
            if (self.doc is not None and self.doc_path and os.path.isfile(self.doc_path))
            else None
        )
        pw_a = self._doc_password if path_a else None
        path_b = None
        pw_b = None
        for tid in self._tab_order:
            if tid == self._active_tab_id:
                continue
            cand_p = self._tabs.get(tid, {}).get("doc_path")
            if cand_p and os.path.isfile(cand_p) and (not path_a or not is_same_path(cand_p, path_a)):
                path_b = cand_p
                pw_b = self._tabs.get(tid, {}).get("doc_password")
                break

        dlg = PDFCompareDialog(
            self,
            initial_path_a=path_a,
            initial_pw_a=pw_a,
            initial_path_b=path_b,
            initial_pw_b=pw_b,
        )
        self._compare_dialog = dlg
        return dlg

    # ======================== 13. UZAKTAN GÜNCELLEME MERKEZİ ========================
    def _open_remote_updater_window(self):
        if self._update_dialog is not None and self._update_dialog.winfo_exists():
            self._update_dialog.lift()
            self._update_dialog.focus()
            return
        self._update_dialog = RemoteUpdateDialog(
            self,
            self.updater_service,
            on_restart_requested=self._restart_for_applied_update,
            on_update_found_badge=self._on_remote_update_badge_state,
            initial_result=self._latest_update_result,
        )

    def _on_remote_update_badge_state(self, res: UpdateCheckResult | None):
        if not self.winfo_exists() or not hasattr(self, "btn_check_updates"):
            return
        is_compact = getattr(self, "_ribbon_header_layout_mode", "") == "compact"
        if res is not None and res.has_update:
            self._has_pending_remote_update = True
            self._latest_update_result = res
            self.btn_check_updates.configure(
                text=f"v{res.remote_version}" if is_compact else f"v{res.remote_version} Hazır",
                image=self.icons.get("update_badge", self.icons["update"]),
                width=78 if is_compact else 116,
                fg_color="#FEF3C7",
                hover_color="#FDE68A",
                border_color="#F59E0B",
                text_color="#9A3412",
            )
        else:
            self._has_pending_remote_update = False
            self.btn_check_updates.configure(
                text="" if is_compact else "Güncelle",
                image=self.icons["update"],
                width=36 if is_compact else 96,
                fg_color="#ECFDF5",
                hover_color="#D1FAE5",
                border_color="#A7F3D0",
                text_color="#065F46",
            )

    def _silent_check_updates_on_startup(self):
        if not self.winfo_exists():
            return
        if not self.update_config.data.get("auto_check", True):
            return
        if not self.update_config.has_configured_source():
            return

        def _worker():
            try:
                res = self.updater_service.check_for_updates(timeout=8.0)
                if res.has_update:
                    self._ui_dispatcher.post(self._on_remote_update_badge_state, res)
            except Exception:
                pass

        self._ui_dispatcher.begin_work()

        def _wrapped():
            try:
                _worker()
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=_wrapped, daemon=True).start()

    def _restart_for_applied_update(self, apply_kind: str, target_path: str):
        reopen_pdf = self.doc_path if (self.doc_path and os.path.isfile(self.doc_path)) else None
        self._on_app_close()
        try:
            still_alive = self.winfo_exists()
        except Exception:
            still_alive = False
        if not still_alive:
            launch_restart_or_installer(apply_kind, target_path, reopen_pdf_path=reopen_pdf)

    # ======================== 14. WINDOWS / AI / PİPER SESLİ OKUMA (READ ALOUD) ========================
    def _ensure_tts_engine(self) -> WindowsTTSEngine:
        if getattr(self, "_tts_engine", None) is None:
            self._tts_engine = get_tts_engine()
        return self._tts_engine

    def _populate_tts_voices_async(self):
        eng = self._ensure_tts_engine()
        self._tts_voice_map = getattr(self, "_tts_voice_map", {})
        self._ui_dispatcher.begin_work()

        def _worker():
            try:
                voices = eng.list_voices()
                self._ui_dispatcher.post(self._on_tts_voices_loaded, voices)
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_tts_voices_loaded(self, voices: list[dict]):
        if not self.winfo_exists() or not hasattr(self, "cmb_tts_voice"):
            return
        if not voices:
            return
        labels: list[str] = []
        vmap: dict[str, str] = {}
        for v in voices:
            lbl = v["name"]
            if lbl in vmap:
                lbl = f"{lbl} [{v.get('lang', '')}]"
            labels.append(lbl)
            vmap[lbl] = v["id"]
        self._tts_voice_map = vmap
        self.cmb_tts_voice.configure(values=labels)
        cur = self.cmb_tts_voice.get()
        if cur not in vmap and labels:
            self.cmb_tts_voice.set(labels[0])
            self._ensure_tts_engine().set_voice(vmap[labels[0]])

    def open_read_aloud_bar(self, auto_start: bool = True):
        if not getattr(self, "_tts_bar_visible", False):
            self._tts_bar_visible = True
            self._sync_top_bars_visibility()
            self._populate_tts_voices_async()
        if auto_start and self.doc is not None:
            self.start_read_aloud(from_selection=bool(self._last_sel_spans))

    def close_read_aloud_bar(self):
        self.stop_read_aloud()
        self._tts_bar_visible = False
        self._sync_top_bars_visibility()

    def _selected_tts_rate(self) -> float:
        raw = self.cmb_tts_rate.get() if hasattr(self, "cmb_tts_rate") else "1.0x"
        try:
            return float(str(raw).lower().replace("x", "").strip())
        except Exception:
            return 1.0

    def _selected_tts_lang(self) -> str:
        raw = (self.cmb_tts_lang.get() if hasattr(self, "cmb_tts_lang") else "Otomatik").strip().lower()
        if raw.startswith("türk") or raw == "tr":
            return "tr"
        if raw.startswith("ing") or raw == "en":
            return "en"
        return "auto"

    def _selected_tts_voice_id(self) -> str:
        lbl = self.cmb_tts_voice.get() if hasattr(self, "cmb_tts_voice") else ""
        return getattr(self, "_tts_voice_map", {}).get(lbl, "")

    def _on_tts_rate_change(self, _val=None):
        rate = self._selected_tts_rate()
        if getattr(self, "_tts_engine", None) is not None:
            self._tts_engine.set_rate(rate)
        if hasattr(self, "btn_tts_play") and getattr(self, "_tts_engine", None) and self._tts_engine.is_playing:
            self.btn_tts_play.configure(text="⏸ Duraklat")
        self.status_label.configure(text=f"Sesli okuma hızı: {rate:.1f}x")

    def _on_tts_lang_change(self, _val=None):
        lang_c = self._selected_tts_lang()
        if getattr(self, "_tts_engine", None) is not None:
            self._tts_engine.set_forced_lang(lang_c)
        lbl = {"tr": "Türkçe", "en": "İngilizce"}.get(lang_c, "Otomatik")
        self.status_label.configure(text=f"Sesli okuma dili: {lbl}")

    def _on_tts_voice_change(self, _val=None):
        vid = self._selected_tts_voice_id()
        if getattr(self, "_tts_engine", None) is not None:
            self._tts_engine.set_voice(vid)

    def _build_tts_queue(self, from_selection: bool = True) -> list[dict]:
        if self.doc is None or self.total_pages <= 0:
            return []
        start_page = max(0, min(self.current_page, self.total_pages - 1))
        start_char = 0
        if from_selection and self._last_sel_spans:
            start_page, lo0, _hi0 = self._last_sel_spans[0]
            start_char = max(0, int(lo0))

        queue: list[dict] = []
        end_page = min(self.total_pages, start_page + 25)
        for p_idx in range(start_page, end_page):
            pg = self.doc[p_idx]
            try:
                raw_chars, _lines = self._get_cached_raw_text(p_idx, pg)
            finally:
                del pg
            if not raw_chars:
                continue
            lo_filter = start_char if p_idx == start_page else 0
            sents = split_page_sentences(raw_chars, start_lo=lo_filter)
            for s_i, s in enumerate(sents, start=1):
                queue.append({
                    "page_idx": p_idx,
                    "lo": s["lo"],
                    "hi": s["hi"],
                    "text": s["text"],
                    "page_lang": s.get("page_lang", ""),
                    "sent_num": s_i,
                    "page_total": len(sents),
                })
        return queue

    def start_read_aloud(self, from_selection: bool = True):
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce sesli okutmak istediğiniz PDF belgesini açın.")
            return
        if not self._tts_bar_visible:
            self._tts_bar_visible = True
            self._sync_top_bars_visibility()
            self._populate_tts_voices_async()
        queue = self._build_tts_queue(from_selection=from_selection)
        if not queue:
            self.lbl_tts_status.configure(text="Okunacak metin katmanı bulunamadı (taranmış sayfa için OCR uygulayın).")
            self.status_label.configure(text="Sesli okuma: Bu sayfalarda metin bulunamadı.")
            return

        self._tts_items = queue
        self._tts_cur_idx = 0
        eng = self._ensure_tts_engine()
        if hasattr(self, "btn_tts_play"):
            self.btn_tts_play.configure(text="⏸ Duraklat")
        if hasattr(self, "lbl_tts_status"):
            self.lbl_tts_status.configure(text="⏳ Ses hazırlanıyor...")

        def _tts_done(g):
            self._ui_dispatcher.post(self._on_tts_finished, g)
            self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        def _tts_err(g, err):
            self._ui_dispatcher.post(self._on_tts_error, g, err)
            self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        self._ui_dispatcher.begin_work()
        eng.speak_queue(
            queue,
            voice_id=self._selected_tts_voice_id(),
            rate=self._selected_tts_rate(),
            forced_lang=self._selected_tts_lang(),
            session_gen_cb=lambda g: setattr(self, "_tts_ui_gen", g),
            on_item=lambda g, idx, item: self._ui_dispatcher.post(self._on_tts_sentence_progress, g, idx, item),
            on_done=_tts_done,
            on_error=_tts_err,
        )

    def toggle_read_aloud_play_pause(self):
        eng = getattr(self, "_tts_engine", None)
        if eng is None or not eng.is_playing:
            self.start_read_aloud(from_selection=bool(self._last_sel_spans))
            return
        if eng.is_paused:
            eng.resume()
            self.btn_tts_play.configure(text="⏸ Duraklat")
            self.lbl_tts_status.configure(text="▶ Okuma sürdürülüyor...")
        else:
            eng.pause()
            self.btn_tts_play.configure(text="▶ Devam Et")
            self.lbl_tts_status.configure(text="⏸ Duraklatıldı")

    def skip_read_aloud(self, delta: int):
        eng = getattr(self, "_tts_engine", None)
        if eng is not None and eng.is_playing:
            if hasattr(self, "btn_tts_play"):
                self.btn_tts_play.configure(text="⏸ Duraklat")
            eng.skip_delta(delta)

    def stop_read_aloud(self):
        self._tts_ui_gen = getattr(self, "_tts_ui_gen", 0) + 1
        if getattr(self, "_tts_engine", None) is not None:
            self._tts_engine.stop()
        if hasattr(self, "canvas"):
            self.canvas.delete("tts_highlight")
        if hasattr(self, "btn_tts_play"):
            self.btn_tts_play.configure(text="▶ Başlat")
        if hasattr(self, "lbl_tts_status"):
            self.lbl_tts_status.configure(text="Durduruldu")

    def _on_tts_sentence_progress(self, gen: int, idx: int | None = None, item: dict | None = None):
        # Eski 2-argümanlı test çağrılarıyla (idx, item) geriye dönük uyum:
        if isinstance(idx, dict) and item is None:
            item = idx
            idx = gen
            gen = getattr(self, "_tts_ui_gen", 0)
        elif gen != getattr(self, "_tts_ui_gen", 0):
            return
        if not self.winfo_exists() or self.doc is None or item is None:
            return
        self._tts_cur_idx = int(idx or 0)
        p_idx = int(item["page_idx"])
        if self._get_rendered_page_by_id(p_idx) is None:
            self.go_to_page(p_idx)
        p_entry = self._get_rendered_page_by_id(p_idx)
        self.canvas.delete("tts_highlight")
        if p_entry is not None:
            chars = p_entry.get("chars") or []
            if chars:
                lo = max(0, min(item["lo"], len(chars) - 1))
                hi = max(lo, min(item["hi"], len(chars) - 1))
                rects = build_line_selection_rects(chars, lo, hi)
                for rx0, ry0, rx1, ry1 in rects:
                    self.canvas.create_rectangle(
                        rx0 - 2, ry0 - 1, rx1 + 2, ry1 + 1,
                        outline="#D97706", fill="#FDE68A", stipple="gray25", width=1.6, tags="tts_highlight",
                    )
                if rects:
                    sr_parts = str(self.canvas.cget("scrollregion") or "").split()
                    tot_h = (float(sr_parts[3]) - float(sr_parts[1])) if len(sr_parts) == 4 else 0.0
                    if tot_h > 1.0:
                        first_y0 = rects[0][1]
                        last_y1 = rects[-1][3]
                        vis_top = self.canvas.canvasy(0)
                        vis_bot = self.canvas.canvasy(max(100, self.canvas.winfo_height()))
                        if first_y0 < vis_top + 20 or last_y1 > vis_bot - 30:
                            self.canvas.yview_moveto(max(0.0, (first_y0 - 90.0) / tot_h))
                            if self.view_mode == "continuous":
                                self._schedule_continuous_sync()
        if hasattr(self, "lbl_tts_status"):
            self.lbl_tts_status.configure(
                text=f"Sayfa {p_idx + 1} • Cümle {item['sent_num']}/{item['page_total']} okunuyor"
            )

    def _on_tts_finished(self, gen: int = 0):
        if gen and gen != getattr(self, "_tts_ui_gen", 0):
            return
        if not self.winfo_exists():
            return
        self.canvas.delete("tts_highlight")
        if hasattr(self, "btn_tts_play"):
            self.btn_tts_play.configure(text="▶ Başlat")
        if hasattr(self, "lbl_tts_status"):
            self.lbl_tts_status.configure(text="✓ Okuma tamamlandı")

    def _on_tts_error(self, gen: int = 0, err_msg: str = ""):
        if gen and gen != getattr(self, "_tts_ui_gen", 0):
            return
        if not self.winfo_exists():
            return
        self.canvas.delete("tts_highlight")
        if hasattr(self, "btn_tts_play"):
            self.btn_tts_play.configure(text="▶ Başlat")
        if hasattr(self, "lbl_tts_status"):
            self.lbl_tts_status.configure(text=f"⚠ Ses hatası: {err_msg[:60]}")
