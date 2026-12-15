"""Tam ekran, çoklu sekme, sürükle-bırak, doküman yükleme/kaydetme, TOC ve küçük resimler."""

from pdf_editor.ui.reader._shared import *  # noqa: F401, F403


class ReaderDocumentMixin:
    """Tam ekran, çoklu sekme, sürükle-bırak, doküman yükleme/kaydetme, TOC ve küçük resimler."""

    # ======================== 5. TAM EKRAN MODU ========================
    def _build_fullscreen_exit_btn(self):
        self.btn_exit_fullscreen = ctk.CTkButton(
            self,
            text="✕   Tam Ekrandan Çık",
            command=self.toggle_fullscreen,
            width=175,
            height=36,
            corner_radius=18,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["rose_bg"],
            hover_color=COLORS["rose_hover"],
            border_width=1,
            border_color=COLORS["rose_border"],
            text_color=COLORS["rose_text"],
        )

    def _on_fullscreen_motion(self, event):
        if not self.is_fullscreen:
            return
        rel_y = event.y_root - self.winfo_rooty()
        if rel_y <= 50:
            if not self._fs_exit_shown:
                self._fs_exit_shown = True
                self.btn_exit_fullscreen.place(relx=0.5, y=14, anchor="n")
                self.btn_exit_fullscreen.lift()
        elif rel_y > 80 and self._fs_exit_shown:
            self._fs_exit_shown = False
            self.btn_exit_fullscreen.place_forget()

    def toggle_fullscreen(self):
        self.is_fullscreen = not self.is_fullscreen
        self.attributes("-fullscreen", self.is_fullscreen)
        panes = self.paned_window.panes()

        if self.is_fullscreen:
            self._pre_fs_left = str(self.left_sidebar) in panes
            self._pre_fs_right = str(self.right_panel) in panes
            self._sync_top_bars_visibility()
            self.bottom_bar.pack_forget()
            if self._pre_fs_left:
                self.paned_window.forget(self.left_sidebar)
            if self._pre_fs_right:
                self.paned_window.forget(self.right_panel)
            self.status_label.configure(text="Tam ekran: Çıkmak için üst kenara gelip çarpıya veya ESC tuşuna basın.")
        else:
            self._fs_exit_shown = False
            self.btn_exit_fullscreen.place_forget()
            self._sync_top_bars_visibility()
            self.bottom_bar.pack(fill="x", side="bottom")
            if self._pre_fs_left and str(self.left_sidebar) not in panes:
                self.paned_window.insert(0, self.left_sidebar, weight=0)
            if self._pre_fs_right and str(self.right_panel) not in self.paned_window.panes():
                self.paned_window.add(self.right_panel, weight=0)
        self._sync_sidebar_toggle_buttons()
        self.update_idletasks()
        self.render_view()

    def _sync_sidebar_toggle_buttons(self):
        panes = self.paned_window.panes()
        left_open = str(self.left_sidebar) in panes
        right_open = str(self.right_panel) in panes

        self.btn_toggle_left.configure(
            fg_color="#EEF4FF" if left_open else "transparent",
            hover_color="#DCE8FF" if left_open else "#E4DFD6",
            border_width=1 if left_open else 0,
            border_color="#BFDBFE" if left_open else COLORS["sand_border"],
            text_color="#1E3A8A" if left_open else COLORS["sand_text"],
        )
        self.btn_toggle_right.configure(
            fg_color="#ECFDF5" if right_open else "transparent",
            hover_color="#D1FAE5" if right_open else "#E4DFD6",
            border_width=1 if right_open else 0,
            border_color="#A7F3D0" if right_open else COLORS["sand_border"],
            text_color="#065F46" if right_open else COLORS["sand_text"],
        )

    def toggle_left_sidebar(self):
        if str(self.left_sidebar) in self.paned_window.panes():
            self.paned_window.forget(self.left_sidebar)
        else:
            self.paned_window.insert(0, self.left_sidebar, weight=0)
            if self._toc_scan_pending and self.doc is not None:
                self._start_async_toc_scan()
            if self._thumbs_pending and self.doc is not None:
                self._thumbs_pending = False
                self._load_next_thumbnail_batch()
            self.update_idletasks()
            self.thumbs_canvas.configure(scrollregion=self.thumbs_canvas.bbox("all"))
            self._highlight_active_left_thumb(self.current_page)
        self._sync_sidebar_toggle_buttons()
        if self.doc is not None and self.fit_mode in ("page", "width"):
            self.update_idletasks()
            self.render_view()

    def toggle_right_panel(self):
        if str(self.right_panel) in self.paned_window.panes():
            self.paned_window.forget(self.right_panel)
        else:
            self.paned_window.add(self.right_panel, weight=0)
            if self._notes_summary_dirty:
                self._refresh_notes_summary_panel()
            self._refresh_glossary_and_history_panel()
        self._sync_sidebar_toggle_buttons()
        if self.doc is not None and self.fit_mode in ("page", "width"):
            self.update_idletasks()
            self.render_view()

    def set_reading_theme(self, theme_key: str):
        if theme_key not in READING_THEMES:
            theme_key = "normal"
        self.reading_theme = theme_key
        t = READING_THEMES[theme_key]
        self.canvas.configure(bg=t["canvas_bg"])
        is_dark = theme_key == "dark"
        is_sepia = theme_key == "sepia"
        self.btn_reading_theme.configure(
            text=f"Tema:\n{t['label']}",
            fg_color="#282C34" if is_dark else ("#FEF3C7" if is_sepia else "transparent"),
            hover_color="#383D47" if is_dark else ("#FDE68A" if is_sepia else "#F3EFE8"),
            border_width=1 if (is_dark or is_sepia) else 0,
            border_color="#4B5563" if is_dark else ("#F59E0B" if is_sepia else COLORS["border"]),
            text_color="#E5E7EB" if is_dark else ("#78350F" if is_sepia else "#2C2622"),
        )
        self.render_view()
        self.status_label.configure(text=f"Okuma modu: {t['label']} (Değiştirmek için Ctrl+D)")

    def cycle_reading_theme(self):
        order = ("normal", "sepia", "dark")
        cur_i = order.index(self.reading_theme) if self.reading_theme in order else 0
        self.set_reading_theme(order[(cur_i + 1) % len(order)])

    def _setup_windows_drag_drop(self):
        if sys.platform != "win32" or self._dnd_old_proc is not None or not self.winfo_exists():
            return
        try:
            self.update_idletasks()
            user32 = ctypes.windll.user32
            shell32 = ctypes.windll.shell32
            GWL_WNDPROC = -4
            WM_DROPFILES = 0x0233
            LONG_PTR = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(LONG_PTR, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = LONG_PTR
            user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, LONG_PTR]
            user32.SetWindowLongPtrW.restype = LONG_PTR
            user32.CallWindowProcW.argtypes = [LONG_PTR, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.CallWindowProcW.restype = LONG_PTR
            shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
            shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
            shell32.DragQueryFileW.restype = wintypes.UINT
            shell32.DragFinish.argtypes = [wintypes.HANDLE]

            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            if not hwnd:
                return
            shell32.DragAcceptFiles(hwnd, True)

            def _dnd_proc(h, msg, wp, lp):
                if msg == WM_DROPFILES:
                    hdrop = wintypes.HANDLE(wp)
                    dropped_pdf = None
                    try:
                        count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
                        for idx in range(count):
                            buf = ctypes.create_unicode_buffer(1024)
                            shell32.DragQueryFileW(hdrop, idx, buf, 1024)
                            candidate = buf.value.strip()
                            if candidate and os.path.isfile(candidate) and candidate.lower().endswith(".pdf"):
                                dropped_pdf = candidate
                                break
                    finally:
                        shell32.DragFinish(hdrop)
                    if dropped_pdf:
                        self.after(10, lambda p=dropped_pdf: self._open_dropped_pdf(p))
                    return 0
                return user32.CallWindowProcW(self._dnd_old_proc, h, msg, wp, lp)

            proc_ref = WNDPROC(_dnd_proc)
            ptr_val = ctypes.cast(proc_ref, ctypes.c_void_p).value
            old_proc = user32.SetWindowLongPtrW(hwnd, GWL_WNDPROC, ptr_val)
            if old_proc:
                self._dnd_hwnd = hwnd
                self._dnd_old_proc = old_proc
                self._dnd_wndproc_ref = proc_ref
        except Exception:
            self._dnd_hwnd = None
            self._dnd_old_proc = None
            self._dnd_wndproc_ref = None

    def _teardown_windows_drag_drop(self):
        if sys.platform != "win32" or not self._dnd_old_proc or not self._dnd_hwnd:
            return
        try:
            ctypes.windll.user32.SetWindowLongPtrW(self._dnd_hwnd, -4, self._dnd_old_proc)
        except Exception:
            pass
        self._dnd_hwnd = None
        self._dnd_old_proc = None
        self._dnd_wndproc_ref = None

    def _open_dropped_pdf(self, pdf_path: str):
        self.load_pdf(pdf_path)

    def _prune_render_cache_to(self, max_bytes: int):
        while len(self._page_image_cache) > 1 and self._cache_bytes_used > max_bytes:
            _, evicted = self._page_image_cache.popitem(last=False)
            self._cache_bytes_used = max(0, self._cache_bytes_used - evicted.width * evicted.height * 3)

    def _save_active_tab_snapshot(self, prune_passive: bool = False):
        if not self._active_tab_id or self._active_tab_id not in self._tab_order:
            return
        if prune_passive:
            self._prune_render_cache_to(PASSIVE_TAB_CACHE_BYTES)
        scroll_y = 0.0
        try:
            scroll_y = float(self.canvas.yview()[0])
        except Exception:
            pass
        self._tabs[self._active_tab_id] = {
            "doc": self.doc,
            "doc_path": self.doc_path,
            "doc_password": self._doc_password,
            "current_page": self.current_page,
            "total_pages": self.total_pages,
            "zoom_level": self.zoom_level,
            "fit_mode": self.fit_mode,
            "view_mode": self.view_mode,
            "reading_theme": self.reading_theme,
            "has_unsaved_annots": self.has_unsaved_annots,
            "sticky_cache": self._sticky_cache,
            "freetext_meta": self._freetext_meta,
            "ink_undo_stack": self._ink_undo_stack,
            "cmd_history": self._cmd_history,
            "raw_text_cache": self._raw_text_cache,
            "proj_meta_cache": self._proj_meta_cache,
            "page_image_cache": self._page_image_cache,
            "page_annot_summary_cache": self._page_annot_summary_cache,
            "cache_bytes_used": self._cache_bytes_used,
            "page_versions": self._page_versions,
            "page_sizes_pt": self._page_sizes_pt,
            "fallback_unsaved_tmp": self._fallback_unsaved_tmp,
            "toc_all_entries": list(self._toc_all_entries),
            "toc_source_kind": self._toc_source_kind,
            "toc_scan_pending": self._toc_scan_pending,
            "nav_history": list(self._nav_history),
            "scroll_frac_y": scroll_y,
        }

    def _detach_empty_doc_caches(self):
        self._doc_password = None
        self._sticky_cache = {}
        self._freetext_meta = {}
        self._ink_undo_stack = []
        self._cmd_history = DocumentCommandHistory()
        self._nav_history = []
        self._last_hover_link = None
        self._link_hover_status_active = False
        self._cancel_active_stroke()
        self._raw_text_cache = OrderedDict()
        self._proj_meta_cache = OrderedDict()
        self._page_image_cache = OrderedDict()
        self._page_annot_summary_cache = None
        self._notes_summary_dirty = True
        self._cache_bytes_used = 0
        self._page_versions = {}
        self._page_sizes_pt = []
        self._continuous_layout.clear()
        self._continuous_y_ends.clear()
        self._continuous_rendered_set.clear()
        self._continuous_page_entries.clear()
        self._continuous_page_photos.clear()
        self._rendered_pages.clear()
        self._rendered_photos.clear()
        self._trans_last_ctx = None
        self._sel_anchor = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self._drawn_sel_sig = None
        self._sel_overlay_photos.clear()
        self._find_gen += 1
        self._find_matches.clear()
        self._find_current_idx = -1
        self.find_bar.set_match_status(0, 0, not_found=False)

    def _load_tab_snapshot(self, tab_id: str):
        st = self._tabs[tab_id]
        self._active_tab_id = tab_id
        self.doc = st["doc"]
        self.doc_path = st["doc_path"]
        self._doc_password = st.get("doc_password")
        self.current_page = st["current_page"]
        self.total_pages = st["total_pages"]
        self.zoom_level = st["zoom_level"]
        self.fit_mode = st["fit_mode"]
        self.view_mode = st["view_mode"]
        self._sticky_cache = st["sticky_cache"]
        self._freetext_meta = st["freetext_meta"]
        self._ink_undo_stack = st["ink_undo_stack"]
        self._cmd_history = st.get("cmd_history") or DocumentCommandHistory()
        self._nav_history = list(st.get("nav_history") or [])
        self._last_hover_link = None
        self._link_hover_status_active = False
        self._raw_text_cache = st["raw_text_cache"]
        self._proj_meta_cache = st.get("proj_meta_cache") or OrderedDict()
        self._page_image_cache = st["page_image_cache"]
        self._page_annot_summary_cache = st.get("page_annot_summary_cache")
        self._notes_summary_dirty = True
        self._cache_bytes_used = st["cache_bytes_used"]
        self._page_versions = st["page_versions"]
        self._page_sizes_pt = st["page_sizes_pt"]
        self._fallback_unsaved_tmp = st["fallback_unsaved_tmp"]
        self._continuous_layout.clear()
        self._continuous_y_ends.clear()
        self._continuous_rendered_set.clear()
        self._continuous_page_entries.clear()
        self._continuous_page_photos.clear()
        self._rendered_pages.clear()
        self._rendered_photos.clear()
        self._trans_last_ctx = None
        self._sel_anchor = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self._drawn_sel_sig = None
        self._sel_overlay_photos.clear()
        self._find_gen += 1
        self._find_matches.clear()
        self._find_current_idx = -1
        self.find_bar.set_match_status(0, 0, not_found=False)

        self._mark_unsaved(bool(st["has_unsaved_annots"]), force_ui=False)
        self._sync_view_mode_buttons()
        filename = os.path.basename(self.doc_path or "Belge.pdf")
        short_name = filename if len(filename) <= 30 else filename[:27] + "..."
        self.lbl_doc_title.configure(text=short_name, text_color=COLORS["text_main"])
        self.lbl_page_count.configure(text=f"/ {self.total_pages}")
        self.title(f"{filename} — PDF Düzenleyici Pro v{APP_VERSION}")
        if st.get("toc_all_entries") or (not st.get("toc_scan_pending", True) and st.get("toc_source_kind")):
            self._toc_gen += 1
            self._toc_scan_pending = bool(st.get("toc_scan_pending", False))
            self.toc_search_var.set("")
            self._apply_toc_result(list(st.get("toc_all_entries") or []), st.get("toc_source_kind", "empty"))
            if self._toc_scan_pending and str(self.left_sidebar) in self.paned_window.panes():
                self._start_async_toc_scan()
        else:
            self._populate_toc()
        self._populate_left_thumbnails()
        self._sync_top_bars_visibility()
        self._render_tab_bar()
        self.update_idletasks()
        self.render_view()
        if st.get("view_mode") == "continuous" and st.get("scroll_frac_y", 0.0) > 0:
            self.canvas.yview_moveto(st["scroll_frac_y"])
            self._sync_continuous_visible_pages(force=False)
        self._refresh_right_panel_tabs()
        self.status_label.configure(text=f"Aktif sekme: {filename} ({self.total_pages} sayfa)")

    def switch_tab(self, tab_id: str):
        if tab_id == self._active_tab_id or tab_id not in self._tabs:
            return
        self._cancel_active_ocr()
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._close_inline_text_editor()
        self._close_widget_editor()
        self._close_snapshot_toast()
        self._close_translation_popup()
        self._close_selection_toolbar()
        self._save_recent_doc_state()
        self._save_active_tab_snapshot(prune_passive=True)
        self._load_tab_snapshot(tab_id)

    def close_tab(self, tab_id: str) -> bool:
        if tab_id not in self._tabs:
            return True
        is_act = tab_id == self._active_tab_id
        unsaved = self.has_unsaved_annots if is_act else bool(self._tabs[tab_id].get("has_unsaved_annots"))
        if unsaved:
            if not is_act:
                self.switch_tab(tab_id)
            res = messagebox.askyesnocancel(
                "Kaydedilmemiş Değişiklikler",
                f"'{os.path.basename(self.doc_path or 'PDF')}' üzerinde kaydedilmemiş değişiklikler var.\nSekmeyi kapatmadan önce kaydetmek ister misiniz?",
            )
            if res is None:
                return False
            if res is True and not self.save_pdf_inplace():
                return False

        self._save_recent_doc_state()
        if is_act:
            self._save_active_tab_snapshot()
        closed = self._tabs.pop(tab_id)
        if tab_id in self._tab_order:
            idx = self._tab_order.index(tab_id)
            self._tab_order.pop(idx)
        else:
            idx = 0
        try:
            if closed.get("doc") is not None:
                closed["doc"].close()
        except Exception:
            pass
        tmp_f = closed.get("fallback_unsaved_tmp")
        if tmp_f and os.path.exists(tmp_f):
            try:
                os.remove(tmp_f)
            except Exception:
                pass

        if not self._tab_order:
            self._active_tab_id = None
            self.doc = None
            self.doc_path = None
            self.total_pages = 0
            self.current_page = 0
            self._fallback_unsaved_tmp = None
            self._detach_empty_doc_caches()
            self.canvas.delete("all")
            self._populate_toc()
            self._populate_left_thumbnails()
            self._mark_unsaved(False)
            self.lbl_doc_title.configure(text="Belge seçilmedi", text_color=COLORS["text_muted"])
            self.lbl_page_count.configure(text="/ 0")
            self.entry_page.delete(0, "end")
            self.entry_page.insert(0, "0")
            self.title(f"PDF Düzenleyici Pro v{APP_VERSION}")
            self._sync_top_bars_visibility()
            self._render_tab_bar()
            self.status_label.configure(text="Tüm sekmeler kapatıldı.")
            return True

        if is_act:
            next_idx = min(idx, len(self._tab_order) - 1)
            next_tid = self._tab_order[next_idx]
            self._load_tab_snapshot(next_tid)
        else:
            self._sync_top_bars_visibility()
            self._render_tab_bar()
        return True

    # ======================== 6. DOKÜMAN YÜKLEME & GÜVENLİ KAYDETME ========================
    def _cleanup_fallback_tmp(self):
        if self._fallback_unsaved_tmp and os.path.exists(self._fallback_unsaved_tmp):
            try:
                os.remove(self._fallback_unsaved_tmp)
            except Exception:
                pass
        self._fallback_unsaved_tmp = None

    def _load_recent_doc_state(self, path: str) -> dict | None:
        return self._session_mgr.load_doc_state(path)

    def _save_recent_doc_state(self):
        if not self.doc_path or self.doc is None:
            return
        scroll_y = 0.0
        try:
            scroll_y = float(self.canvas.yview()[0])
        except Exception:
            pass
        self._session_mgr.save_doc_state(
            self.doc_path,
            page=self.current_page,
            total_pages=self.total_pages,
            view_mode=self.view_mode,
            zoom_level=self.zoom_level,
            fit_mode=self.fit_mode,
            reading_theme=self.reading_theme,
            scroll_frac_y=scroll_y,
        )

    def _save_all_tabs_recent_state(self):
        """Kapanışta yalnızca aktif sekmeyi değil, tüm açık sekmelerin kaldığı sayfaları kaydeder."""
        self._save_active_tab_snapshot()
        items: list[dict] = []
        for tid in self._tab_order:
            st = self._tabs.get(tid)
            if not st or not st.get("doc_path"):
                continue
            items.append(
                {
                    "path": st["doc_path"],
                    "page": st.get("current_page", 0),
                    "total_pages": st.get("total_pages", 0),
                    "view_mode": st.get("view_mode", "single"),
                    "zoom_level": st.get("zoom_level", 1.0),
                    "fit_mode": st.get("fit_mode", "page"),
                    "reading_theme": st.get("reading_theme", self.reading_theme),
                    "scroll_frac_y": st.get("scroll_frac_y", 0.0),
                }
            )
        if items:
            self._session_mgr.save_many(items)

    def _clear_doc_caches(self):
        self._sticky_cache.clear()
        self._freetext_meta.clear()
        self._ink_undo_stack.clear()
        self._cmd_history.clear()
        self._selected_stamp_ref = None
        self._pending_stamp_payload = None
        self._nav_history.clear()
        self._last_hover_link = None
        self._link_hover_status_active = False
        self._cancel_active_stroke()
        self._raw_text_cache.clear()
        self._proj_meta_cache.clear()
        self._page_image_cache.clear()
        self._page_annot_summary_cache = None
        self._notes_summary_dirty = True
        self._cache_bytes_used = 0
        self._page_versions.clear()
        self._page_sizes_pt.clear()
        self._continuous_layout.clear()
        self._continuous_y_ends.clear()
        self._continuous_rendered_set.clear()
        self._continuous_page_entries.clear()
        self._continuous_page_photos.clear()
        self._trans_last_ctx = None
        self._sel_anchor = None
        self._last_sel_page_and_range = None
        self._last_sel_spans.clear()
        self._drawn_sel_sig = None
        self._sel_overlay_photos.clear()
        self._find_gen += 1
        self._find_matches.clear()
        self._find_current_idx = -1
        self.find_bar.set_match_status(0, 0, not_found=False)

    def _invalidate_page_cache(self, page_idx: int, clear_text: bool = False):
        self._page_versions[page_idx] = self._page_versions.get(page_idx, 0) + 1
        stale_imgs = [k for k in self._page_image_cache if k[0] == page_idx]
        for k in stale_imgs:
            old_im = self._page_image_cache.pop(k, None)
            if old_im is not None:
                self._cache_bytes_used = max(0, self._cache_bytes_used - old_im.width * old_im.height * 3)
        for k in [k for k in self._proj_meta_cache if k[0] == page_idx]:
            self._proj_meta_cache.pop(k, None)
        if clear_text:
            stale_txt = [k for k in self._raw_text_cache if k[0] == page_idx]
            for k in stale_txt:
                self._raw_text_cache.pop(k, None)
        if self._page_annot_summary_cache is not None and self.doc is not None and 0 <= page_idx < self.total_pages:
            pg = self.doc[page_idx]
            self._page_annot_summary_cache[page_idx] = collect_page_annotation_items(
                pg, page_idx, self._sticky_cache, self._freetext_meta
            )
            del pg
        self._notes_summary_dirty = True

    def _commit_page_edit(self, page_idx: int, clear_text: bool = False):
        self._invalidate_page_cache(page_idx, clear_text=clear_text)
        self._mark_unsaved(True)
        self._refresh_single_rendered_page(page_idx)
        self._refresh_right_panel_tabs()

    def open_pdf_dialog(self):
        path = filedialog.askopenfilename(title="Yeni Sekmede Açılacak PDF Dosyasını Seçin", filetypes=[("PDF Dosyaları", "*.pdf")])
        if path:
            self.load_pdf(path)

    def load_pdf(self, path: str, password: str | None = None):
        try:
            existing_tid = None
            for tid in self._tab_order:
                t_path = self.doc_path if tid == self._active_tab_id else self._tabs[tid].get("doc_path")
                if t_path and is_same_path(t_path, path):
                    existing_tid = tid
                    break

            if existing_tid is not None:
                t_unsaved = (
                    self.has_unsaved_annots
                    if existing_tid == self._active_tab_id
                    else bool(self._tabs[existing_tid].get("has_unsaved_annots"))
                )
                if t_unsaved:
                    self.switch_tab(existing_tid)
                    self.status_label.configure(text=f"Bu PDF zaten açık sekmede: {os.path.basename(path)}")
                    return

            new_doc = pymupdf.open(path)
            doc_pw: str | None = None
            if new_doc.needs_pass:
                if password is not None and new_doc.authenticate(password):
                    doc_pw = password
                else:
                    pw = prompt_pdf_password(
                        self,
                        os.path.basename(path),
                        validator=lambda candidate: bool(new_doc.authenticate(candidate)),
                    )
                    if not pw:
                        new_doc.close()
                        return
                    doc_pw = pw

            self._save_recent_doc_state()
            self._cancel_active_ocr()

            # Açık popup'ları geçerli belge üzerinde kaydet & kapat
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_inline_text_editor()
            self._close_widget_editor()
            self._close_snapshot_toast()
            self._close_translation_popup()
            self._close_selection_toolbar()

            if existing_tid is not None:
                if existing_tid == self._active_tab_id:
                    if self.doc is not None:
                        self.doc.close()
                        self.doc = None
                    self._cleanup_fallback_tmp()
                    self._clear_doc_caches()
                else:
                    old_d = self._tabs[existing_tid].get("doc")
                    if old_d is not None:
                        old_d.close()
                    self._tabs[existing_tid]["doc"] = None
                    self._load_tab_snapshot(existing_tid)
                    self._cleanup_fallback_tmp()
                    self._clear_doc_caches()
                target_tid = existing_tid
            else:
                if self._active_tab_id is not None and self.doc is not None:
                    self._save_active_tab_snapshot(prune_passive=True)
                self._detach_empty_doc_caches()
                self._fallback_unsaved_tmp = None
                target_tid = f"tab_{self._next_tab_seq}"
                self._next_tab_seq += 1
                self._tab_order.append(target_tid)
                self._active_tab_id = target_tid

            self.doc = new_doc
            self.doc_path = path
            self._doc_password = doc_pw
            self.total_pages = self.doc.page_count
            # Sayfa boyut listesi yalnızca sürekli görünüm (continuous) gerektiğinde tembel hesaplanır
            self._page_sizes_pt = []
            self.current_page = 0
            self.fit_mode = "width" if self.view_mode == "continuous" else "page"

            saved_st = self._load_recent_doc_state(path)
            if isinstance(saved_st, dict):
                sp = saved_st.get("page")
                if isinstance(sp, int) and 0 <= sp < self.total_pages:
                    self.current_page = sp
                sv = saved_st.get("view_mode")
                if sv in ("single", "double", "continuous"):
                    self.view_mode = sv
                sf = saved_st.get("fit_mode")
                sz = saved_st.get("zoom_level")
                if sf in ("page", "width", None):
                    self.fit_mode = sf
                if sf is None and isinstance(sz, (int, float)) and 0.25 <= sz <= 5.0:
                    self.zoom_level = float(sz)
                sth = saved_st.get("reading_theme")
                if sth in ("normal", "sepia", "dark") and sth != self.reading_theme:
                    self.reading_theme = sth
                    if hasattr(self, "_sync_reading_theme_buttons"):
                        self._sync_reading_theme_buttons()

            self._sync_view_mode_buttons()
            self._left_thumbs.clear()
            self._left_thumb_frames.clear()
            self._active_left_thumb_idx = None
            self._thumb_loaded_count = 0
            self.has_unsaved_annots = False
            self._save_active_tab_snapshot()
            self._save_recent_doc_state()
            self._mark_unsaved(False, force_ui=False)

            filename = os.path.basename(path)
            short_name = filename if len(filename) <= 30 else filename[:27] + "..."
            self.lbl_doc_title.configure(text=short_name, text_color=COLORS["text_main"])
            self.lbl_page_count.configure(text=f"/ {self.total_pages}")
            self.title(f"{filename} — PDF Düzenleyici Pro v{APP_VERSION}")

            self._sync_top_bars_visibility()
            self._render_tab_bar()
            self._populate_toc()
            self._populate_left_thumbnails()

            self.update_idletasks()
            self.render_view()
            self._refresh_right_panel_tabs()
            self.status_label.configure(text=f"Yüklendi: {filename} ({self.total_pages} sayfa)")
        except Exception as e:
            messagebox.showerror("Hata", f"PDF yüklenirken bir hata oluştu:\n{e}")

    def _reopen_doc_with_auth(self, path: str) -> pymupdf.Document:
        d = pymupdf.open(path)
        if d.needs_pass and self._doc_password:
            d.authenticate(self._doc_password)
        return d

    def _write_doc_to_path(self, out_path: str):
        # Açık popup'ların içeriğini belgeye işle ve eski xref tutmamaları için kapat
        self._save_active_sticky_content_if_open()
        self._close_sticky_popup()
        self._close_freetext_editor()
        flush_sticky_cache_to_doc(self.doc, self.total_pages, self._sticky_cache)

        # Küçük resim iş parçacığının dosyayı kilitlemesini engelle
        self._thumb_gen += 1
        enc_kwargs = {"encryption": pymupdf.PDF_ENCRYPT_KEEP} if self._doc_password else {}

        if is_same_path(self.doc_path, out_path) and self._fallback_unsaved_tmp is None:
            # 1) Mümkünse artımlı (incremental) kayıt: çok hızlıdır ve xref numaralarını korur!
            # Not: PyMuPDF 2.1'de aynı açık Document üzerinde 2. kez saveIncr() çağrılırsa ilk EOF'a
            # geri dönüp önceki artımlı kaydı ezdiği için saveIncr() sonrası belge yeniden açılır.
            if self.doc.can_save_incrementally():
                try:
                    self.doc.saveIncr()
                    self.doc.close()
                    self.doc = self._reopen_doc_with_auth(out_path)
                    if self._active_tab_id and self._active_tab_id in self._tabs:
                        self._tabs[self._active_tab_id]["doc"] = self.doc
                    self._sticky_cache.clear()
                    self._proj_meta_cache.clear()
                    self._page_image_cache.clear()
                    self._page_annot_summary_cache = None
                    self._notes_summary_dirty = True
                    self._cache_bytes_used = 0
                    self._page_versions.clear()
                    return
                except Exception:
                    if self.doc is None and os.path.exists(out_path):
                        self.doc = self._reopen_doc_with_auth(out_path)

        if is_same_path(self.doc_path, out_path):
            fd, tmp_path = tempfile.mkstemp(suffix=".pdf", dir=os.path.dirname(out_path))
            os.close(fd)
            try:
                self.doc.save(tmp_path, garbage=3, deflate=True, **enc_kwargs)
                self.doc.close()
                self.doc = None
                os.replace(tmp_path, out_path)
                self._cleanup_fallback_tmp()
                self.doc = self._reopen_doc_with_auth(out_path)
                if self._active_tab_id and self._active_tab_id in self._tabs:
                    self._tabs[self._active_tab_id]["doc"] = self.doc
            except Exception as err:
                # Veri kaybı koruması: os.replace başarısızsa (ör. dosya başka programda açıksa)
                # tmp_path içindeki güncel anotasyonlu belgeyi bellekte açık tut!
                if self.doc is None and os.path.exists(tmp_path):
                    self._cleanup_fallback_tmp()
                    self._fallback_unsaved_tmp = tmp_path
                    self.doc = self._reopen_doc_with_auth(tmp_path)
                    if self._active_tab_id and self._active_tab_id in self._tabs:
                        self._tabs[self._active_tab_id]["doc"] = self.doc
                elif os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass
                raise RuntimeError(
                    f"Dosya başka bir uygulamada açık olduğu için üzerine yazılamadı ({err}).\n\n"
                    "Merak etmeyin: tüm çizim ve notlarınız bellekte korundu! "
                    "Diğer programı kapatıp tekrar Ctrl+S yapabilir veya 'Dosya → Farklı Kaydet' ile yeni isimde kaydedebilirsiniz."
                ) from err
        else:
            self.doc.save(out_path, garbage=3, deflate=True, **enc_kwargs)
            self.doc.close()
            self._cleanup_fallback_tmp()
            self.doc = self._reopen_doc_with_auth(out_path)
            self.doc_path = out_path
            filename = os.path.basename(out_path)
            short_name = filename if len(filename) <= 30 else filename[:27] + "..."
            self.lbl_doc_title.configure(text=short_name)
            self.title(f"{filename} — PDF Düzenleyici Pro v{APP_VERSION}")
            if self._active_tab_id and self._active_tab_id in self._tabs:
                self._tabs[self._active_tab_id]["doc_path"] = out_path
                self._tabs[self._active_tab_id]["doc"] = self.doc
                self._render_tab_bar()

        self._sticky_cache.clear()
        self._freetext_meta.clear()
        self._ink_undo_stack.clear()
        self._cmd_history.clear()
        self._proj_meta_cache.clear()
        self._page_image_cache.clear()
        self._page_annot_summary_cache = None
        self._notes_summary_dirty = True
        self._cache_bytes_used = 0
        self._page_versions.clear()

    def save_pdf_inplace(self) -> bool:
        if self.doc is None or not self.doc_path:
            messagebox.showwarning("Uyarı", "Kaydedilecek açık bir PDF belgesi yok.")
            return False

        self._save_active_sticky_content_if_open()
        try:
            self._write_doc_to_path(self.doc_path)
            self._mark_unsaved(False)
            self.render_view()
            self.status_label.configure(text=f"✓ Asıl PDF üzerine kaydedildi: {os.path.basename(self.doc_path)}")
            return True
        except PermissionError:
            messagebox.showerror(
                "Dosya Kullanımda",
                "Asıl PDF dosyası şu anda başka bir programda (ör. Chrome veya Adobe Reader) açık olduğu için üzerine yazılamadı.\n"
                "Lütfen diğer programı kapatıp tekrar Ctrl+S yapın veya 'Farklı Kaydet' kullanın.",
            )
            return False
        except Exception as e:
            messagebox.showerror("Kayıt Hatası", f"PDF kaydedilirken hata oluştu:\n{e}")
            return False

    def save_pdf_as(self) -> bool:
        if self.doc is None or not self.doc_path:
            messagebox.showwarning("Uyarı", "Kaydedilecek açık bir PDF belgesi yok.")
            return False

        self._save_active_sticky_content_if_open()
        base_name = os.path.splitext(os.path.basename(self.doc_path))[0]
        out_path = filedialog.asksaveasfilename(
            title="PDF'i Farklı Kaydet",
            defaultextension=".pdf",
            initialdir=os.path.dirname(self.doc_path),
            initialfile=f"{base_name}_notlu.pdf",
            filetypes=[("PDF Dosyaları", "*.pdf")],
        )
        if not out_path:
            return False

        try:
            self._write_doc_to_path(out_path)
            self._mark_unsaved(False)
            self.render_view()
            self.status_label.configure(text=f"✓ Farklı kaydedildi: {os.path.basename(out_path)}")
            messagebox.showinfo("Kaydedildi", f"PDF başarıyla kaydedildi!\n\nDosya:\n{out_path}")
            return True
        except Exception as e:
            messagebox.showerror("Kayıt Hatası", f"PDF kaydedilirken hata oluştu:\n{e}")
            return False

    def _on_app_close(self):
        for tid in list(self._tab_order):
            is_act = tid == self._active_tab_id
            unsaved = self.has_unsaved_annots if is_act else bool(self._tabs.get(tid, {}).get("has_unsaved_annots"))
            if unsaved:
                if not is_act:
                    self.switch_tab(tid)
                res = messagebox.askyesnocancel(
                    "Kaydedilmemiş Notlar",
                    f"'{os.path.basename(self.doc_path or 'PDF')}' üzerinde kaydedilmemiş metin kutusu, yapışkan not veya kalem çizimleri var.\nÇıkmadan önce asıl dosyaya kaydetmek ister misiniz?",
                )
                if res is None:
                    return
                if res is True and not self.save_pdf_inplace():
                    return

        self._save_all_tabs_recent_state()
        if self._single_instance_server is not None:
            self._single_instance_server.stop()
            self._single_instance_server = None
        self._thumb_gen += 1
        self._toc_gen += 1
        self._find_gen += 1
        self._cancel_active_translation()
        self._cancel_active_ocr()
        shutdown_ocr_daemon()
        self.find_bar.cancel_pending()
        self._ui_dispatcher.stop()
        for job_attr in ("_resize_job", "_slider_job", "_cont_sync_job", "_sel_autoscroll_job", "_sel_drag_job", "_toc_filter_job", "_ocr_apply_job", "_ribbon_layout_job"):
            job = getattr(self, job_attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, job_attr, None)

        self.translation_cache.close()

        self._teardown_windows_drag_drop()
        self._save_active_tab_snapshot()
        for t_info in self._tabs.values():
            try:
                if t_info.get("doc") is not None:
                    t_info["doc"].close()
            except Exception:
                pass
            tf = t_info.get("fallback_unsaved_tmp")
            if tf and os.path.exists(tf):
                try:
                    os.remove(tf)
                except Exception:
                    pass
        self._tabs.clear()
        self._tab_order.clear()
        self.doc = None
        self._cleanup_fallback_tmp()
        self.destroy()

    def _on_toc_search_key(self, _event=None):
        if self._toc_filter_job is not None:
            try:
                self.after_cancel(self._toc_filter_job)
            except Exception:
                pass
        self._toc_filter_job = self.after(150, self._fire_toc_filter)

    def _fire_toc_filter(self):
        self._toc_filter_job = None
        if self.winfo_exists():
            self._render_toc_tree()

    def _apply_toc_result(self, entries: list[tuple[int, str, int]], source_kind: str):
        self._toc_all_entries = entries
        self._toc_source_kind = source_kind
        count = len(entries)
        source_labels = {
            "outline": f"Yerleşik yer imi • {count} başlık",
            "links": f"Belge içi bağlantılar • {count} başlık",
            "headings": f"Otomatik başlık taraması • {count} başlık",
            "empty": "Başlık veya yer imi bulunamadı",
        }
        self.lbl_toc_source.configure(text=source_labels.get(source_kind, ""))
        self._render_toc_tree()

    def _start_async_toc_scan(self):
        if self.doc is None or not self.doc_path:
            self._toc_scan_pending = False
            return
        self._toc_scan_pending = False
        self._toc_gen += 1
        gen = self._toc_gen
        doc_path = self.doc_path
        doc_pw = self._doc_password
        self.lbl_toc_source.configure(text="Başlıklar taranıyor...")
        self._ui_dispatcher.begin_work()

        def toc_worker():
            try:
                with pymupdf.open(doc_path) as bg_doc:
                    if bg_doc.needs_pass and doc_pw:
                        bg_doc.authenticate(doc_pw)
                    entries, source_kind = extract_document_toc(bg_doc)
                self._ui_dispatcher.post(self._on_async_toc_ready, gen, entries, source_kind)
            except Exception:
                self._ui_dispatcher.post(self._on_async_toc_ready, gen, [], "empty")
            finally:
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=toc_worker, daemon=True).start()

    def _populate_toc(self):
        self._toc_gen += 1
        self._toc_scan_pending = False
        if self.doc is None:
            self._toc_all_entries = []
            self._toc_source_kind = "empty"
            self._render_toc_tree()
            self.lbl_toc_source.configure(text="")
            return

        self.toc_search_var.set("")

        # Yerleşik yer imleri milisaniyeler içinde okunur; yoksa yalnızca Gezinme paneli açıkken arka planda tara
        raw_fast = self.doc.get_toc(simple=False)
        if raw_fast or not self.doc_path:
            entries, source_kind = extract_document_toc(self.doc)
            self._apply_toc_result(entries, source_kind)
            return

        if str(self.left_sidebar) not in self.paned_window.panes():
            self._toc_all_entries = []
            self._toc_source_kind = "empty"
            self._toc_scan_pending = True
            return

        self._start_async_toc_scan()

    def _on_async_toc_ready(self, gen: int, entries: list[tuple[int, str, int]], source_kind: str):
        if gen != self._toc_gen or not self.winfo_exists():
            return
        self._apply_toc_result(entries, source_kind)

    def _render_toc_tree(self):
        for item in self.toc_tree.get_children():
            self.toc_tree.delete(item)
        self._toc_item_pages.clear()

        if not self._toc_all_entries:
            self.toc_tree.insert("", "end", text="Bu PDF'te başlık bulunamadı.", values=("",))
            return

        q = self.toc_search_var.get().strip().lower() if hasattr(self, "toc_search_var") else ""
        if q:
            matched = [(lvl, title, p_idx) for lvl, title, p_idx in self._toc_all_entries if q in title.lower()]
            if not matched:
                self.toc_tree.insert("", "end", text="Eşleşen başlık yok.", values=("",))
                return
            for _, title, p_idx in matched:
                node_id = self.toc_tree.insert("", "end", text=f" {title}", values=(str(p_idx + 1),))
                self._toc_item_pages[node_id] = p_idx
            return

        parent_stack: dict[int, str] = {0: ""}
        for lvl, title, p_idx in self._toc_all_entries:
            for stale_lvl in [k for k in parent_stack if k >= lvl]:
                parent_stack.pop(stale_lvl, None)
            parent = ""
            for prev_lvl in range(lvl - 1, -1, -1):
                if prev_lvl in parent_stack:
                    parent = parent_stack[prev_lvl]
                    break
            node_id = self.toc_tree.insert(
                parent,
                "end",
                text=f" {title}",
                values=(str(p_idx + 1),),
                open=self._toc_expanded_all or (lvl <= 1),
            )
            self._toc_item_pages[node_id] = p_idx
            parent_stack[lvl] = node_id

    def _toggle_toc_expand_all(self):
        self._toc_expanded_all = not self._toc_expanded_all
        self.btn_toc_expand.configure(text="▾" if self._toc_expanded_all else "▸")

        def apply_open(parent: str):
            for cid in self.toc_tree.get_children(parent):
                self.toc_tree.item(cid, open=self._toc_expanded_all)
                apply_open(cid)

        apply_open("")

    def _on_toc_mouse_release(self, event):
        if self.toc_tree.identify_element(event.x, event.y) == "Treeitem.indicator":
            return
        self._on_toc_click()

    def _on_toc_click(self, _event=None):
        selected = self.toc_tree.selection()
        if not selected:
            return
        target_idx = self._toc_item_pages.get(selected[0])
        if target_idx is not None:
            self._push_nav_history()
            self.go_to_page(target_idx)

    def _populate_left_thumbnails(self):
        for w in self.thumbs_inner.winfo_children():
            w.destroy()
        self._left_thumbs.clear()
        self._left_thumb_frames.clear()
        self._active_left_thumb_idx = None
        self._thumb_gen += 1
        self._thumb_loaded_count = 0
        self._thumb_loading_batch = False
        self._thumbs_pending = False
        if self.doc is None or not self.doc_path:
            return
        if str(self.left_sidebar) not in self.paned_window.panes():
            self._thumbs_pending = True
            return
        self._load_next_thumbnail_batch()

    def _load_next_thumbnail_batch(self):
        if self.doc is None or not self.doc_path or self._thumb_loading_batch:
            return
        start_idx = self._thumb_loaded_count
        if start_idx >= self.total_pages:
            return
        end_idx = min(self.total_pages, start_idx + THUMB_BATCH_SIZE)
        self._thumb_loaded_count = end_idx
        self._thumb_loading_batch = True

        gen = self._thumb_gen
        doc_path = self.doc_path
        doc_pw = self._doc_password
        self._ui_dispatcher.begin_work()

        def thumb_worker():
            thumb_doc = None
            try:
                if os.path.getsize(doc_path) <= 25 * 1024 * 1024:
                    with open(doc_path, "rb") as fh:
                        raw_bytes = fh.read()
                    thumb_doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
                else:
                    thumb_doc = pymupdf.open(doc_path)
                if thumb_doc.needs_pass and doc_pw:
                    thumb_doc.authenticate(doc_pw)
                for i in range(start_idx, end_idx):
                    if gen != self._thumb_gen:
                        return
                    img = render_page_thumbnail_pil(thumb_doc[i], dpi=30, max_size=(120, 140))
                    self._ui_dispatcher.post(self._add_single_left_thumb, gen, i, img)
            except Exception:
                return
            finally:
                if thumb_doc is not None:
                    try:
                        thumb_doc.close()
                    except Exception:
                        pass
                self._ui_dispatcher.post(self._on_thumb_batch_finished, gen)
                self._ui_dispatcher.post(self._ui_dispatcher.end_work)

        threading.Thread(target=thumb_worker, daemon=True).start()

    def _on_thumb_batch_finished(self, gen: int):
        if gen == self._thumb_gen:
            self._thumb_loading_batch = False

    def _add_single_left_thumb(self, gen: int, idx: int, img: Image.Image):
        if gen != self._thumb_gen or not self.winfo_exists():
            return
        photo = ImageTk.PhotoImage(img)
        self._left_thumbs[idx] = photo
        is_cur = idx == self.current_page
        frame = tk.Frame(
            self.thumbs_inner,
            bg=COLORS["list_selected"] if is_cur else COLORS["bg_surface"],
            highlightbackground=COLORS["peach_accent"] if is_cur else COLORS["bg_surface"],
            highlightthickness=2 if is_cur else 0,
            pady=6,
        )
        frame.pack(fill="x", padx=10, pady=2)
        self._left_thumb_frames[idx] = frame
        if is_cur:
            self._active_left_thumb_idx = idx
        lbl_img = tk.Label(frame, image=photo, bg=frame["bg"], cursor="hand2")
        lbl_img.image = photo
        lbl_img.pack()
        lbl_img.bind("<Button-1>", lambda _e, p=idx: self.go_to_page(p))
        lbl_txt = tk.Label(
            frame,
            text=f"Sayfa {idx + 1}",
            font=(FONT_FAMILY, 9, "bold" if is_cur else "normal"),
            bg=frame["bg"],
            fg=COLORS["text_main"] if is_cur else COLORS["text_muted"],
        )
        lbl_txt.pack()
        lbl_txt.bind("<Button-1>", lambda _e, p=idx: self.go_to_page(p))

    def _style_single_left_thumb(self, idx: int, is_cur: bool):
        frame = self._left_thumb_frames.get(idx)
        if frame is None or not frame.winfo_exists():
            return
        bg = COLORS["list_selected"] if is_cur else COLORS["bg_surface"]
        frame.configure(
            bg=bg,
            highlightbackground=COLORS["peach_accent"] if is_cur else COLORS["bg_surface"],
            highlightthickness=2 if is_cur else 0,
        )
        for child in frame.winfo_children():
            child.configure(bg=bg)
            if isinstance(child, tk.Label) and child.cget("text"):
                child.configure(
                    font=(FONT_FAMILY, 9, "bold" if is_cur else "normal"),
                    fg=COLORS["text_main"] if is_cur else COLORS["text_muted"],
                )

    def _highlight_active_left_thumb(self, active_idx: int):
        prev_idx = self._active_left_thumb_idx
        if prev_idx == active_idx:
            return
        if prev_idx is not None:
            self._style_single_left_thumb(prev_idx, False)
        self._active_left_thumb_idx = active_idx
        self._style_single_left_thumb(active_idx, True)
