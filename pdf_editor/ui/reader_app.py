"""Ana PDF Okuyucu penceresi — modüler mixin orkestratörü (v3.0 mimarisi)."""

from pdf_editor.ui.reader._shared import *  # noqa: F401, F403
from pdf_editor.ui.reader import (
    ReaderDocumentMixin,
    ReaderInteractionMixin,
    ReaderLayoutMixin,
    ReaderToolbarMixin,
    ReaderTranslationOcrMixin,
    ReaderViewportMixin,
)


class SumatraPDFReaderApp(
    ReaderToolbarMixin,
    ReaderLayoutMixin,
    ReaderDocumentMixin,
    ReaderViewportMixin,
    ReaderInteractionMixin,
    ReaderTranslationOcrMixin,
    ctk.CTk,
):
    """Ana PDF okuyucu, metin seçici ve anotasyon düzenleyici penceresi."""

    def __init__(
        self,
        initial_pdf: str | None = None,
        enable_single_instance: bool = False,
        restore_session: bool = False,
    ):
        if sys.platform == "win32":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PDFDuzenleyiciPro.Reader.2")
            except Exception:
                pass

        self._recent_state_path = os.path.join(DEFAULT_CONFIG_DIR, "recent_state.json")
        self._session_mgr = ReadingSessionManager(state_path=self._recent_state_path)
        self._restore_ws_data: dict | None = None
        init_ui_theme = "cream"
        init_toolbar_mode = "standard"
        init_ribbon_pinned = True
        if restore_session:
            ws = self._session_mgr.load_workspace_session()
            self._restore_ws_data = ws
            cand_th = ws.get("app_theme")
            if cand_th in UI_THEMES:
                init_ui_theme = cand_th
            if ws.get("toolbar_mode") in ("standard", "compact"):
                init_toolbar_mode = str(ws.get("toolbar_mode"))
            init_ribbon_pinned = bool(ws.get("ribbon_pinned", True))

        apply_ui_palette(init_ui_theme)
        ctk.set_appearance_mode(UI_THEMES[init_ui_theme]["ctk_mode"])

        super().__init__()

        self.app_ui_theme: str = init_ui_theme
        self.title(f"PDF Düzenleyici Pro v{APP_VERSION}")
        self.geometry("1280x900")
        if restore_session and isinstance(self._restore_ws_data, dict):
            geom = str(self._restore_ws_data.get("window_geometry") or "").strip()
            if "x" in geom:
                try:
                    self.geometry(geom)
                except Exception:
                    pass
        self.minsize(680, 540)
        self.configure(fg_color=COLORS["bg_main"])
        self._apply_window_icon()

        self.icons = create_modern_icons()

        # Doküman Durumu
        self.doc: pymupdf.Document | None = None
        self.doc_path: str | None = None
        self._doc_password: str | None = None
        self.current_page: int = 0
        self.total_pages: int = 0
        self.zoom_level: float = 1.0
        self.fit_mode: str | None = "width"
        self.view_mode: str = "continuous"
        self.reading_theme: str = UI_THEMES[self.app_ui_theme]["reading_theme"]
        self.is_fullscreen: bool = False
        self.has_unsaved_annots: bool = False
        self._pre_fs_left: bool = False
        self._pre_fs_right: bool = False

        # Çoklu Belge Sekmesi Durumu
        self._tabs: dict[str, dict] = {}
        self._tab_order: list[str] = []
        self._active_tab_id: str | None = None
        self._next_tab_seq: int = 1

        # Windows Doğal Sürükle-Bırak (Drag & Drop) Durumu
        self._dnd_hwnd = None
        self._dnd_old_proc = None
        self._dnd_wndproc_ref = None

        # İçindekiler (TOC) Durumu
        self._toc_all_entries: list[tuple[int, str, int]] = []
        self._toc_source_kind: str = "empty"
        self._toc_scan_pending: bool = False
        self._toc_filter_job: str | None = None
        self._toc_item_pages: dict[str, int] = {}
        self._toc_expanded_all: bool = False

        # Etkileşim Modu ('select', 'edit_text', 'freetext', 'sticky', 'pen', 'shape')
        self.interaction_mode: str = "select"
        self.sticky_color_key: str = "yellow"
        self._active_ribbon_tab: str = "home"
        self._ui_toolbar_mode: str = init_toolbar_mode
        self._ribbon_pinned: bool = init_ribbon_pinned
        self._ribbon_flyout_open: bool = False
        self._ribbon_hide_job: str | None = None
        self._last_tabbar_render_w: int = 0
        self._tabbar_resize_job: str | None = None
        self._compact_mode_btns: dict[str, ctk.CTkButton] = {}
        self._compact_action_btns: list[ctk.CTkButton] = []
        self._compact_seps: list[tk.Frame] = []

        # Kalem ve Geometrik Şekil/Ok Ayarları
        self.pen_color: str = PEN_DEFAULT_COLOR
        self.pen_width: float = 4.0
        self.pen_nib: str = "round"
        self.pen_eraser_mode: bool = False
        self._active_stroke: dict | None = None
        self.shape_kind: str = "arrow_open"
        self.shape_color: str = SHAPE_DEFAULT_COLOR
        self.shape_width: float = 3.0
        self.shape_dashed: bool = False
        self.shape_filled: bool = False
        self._active_shape: dict | None = None
        self.measure_kind: str = "distance"
        self.measure_unit: str = "cm"
        self.measure_scale: float = 1.0
        self._active_measure: dict | None = None
        self._measure_tool_btns: dict[str, ctk.CTkButton] = {}
        self._erasing_drag: bool = False
        self._ink_undo_stack: list[tuple[int, int]] = []
        self._cmd_history = DocumentCommandHistory()

        # Güvenilir Bellek ve Render Önbellekleri
        self._sticky_cache: dict[int, dict] = {}
        self._freetext_meta: dict[int, dict] = {}
        self._raw_text_cache: OrderedDict[tuple[int, int], tuple[list[tuple], list[tuple]]] = OrderedDict()
        self._proj_meta_cache: OrderedDict[tuple[int, int, int, int], dict] = OrderedDict()
        self._page_image_cache: OrderedDict[tuple[int, int, int, int, str], Image.Image] = OrderedDict()
        self._page_annot_summary_cache: dict[int, list[dict]] | None = None
        self._notes_summary_dirty: bool = True
        self._cache_bytes_used: int = 0
        self._page_versions: dict[int, int] = {}
        self._page_sizes_pt: list[tuple[float, float]] = []
        self._thumb_gen: int = 0
        self._thumb_loaded_count: int = 0
        self._thumb_loading_batch: bool = False
        self._thumbs_pending: bool = False
        self._active_left_thumb_idx: int | None = None
        self._toc_gen: int = 0
        self._fallback_unsaved_tmp: str | None = None
        self._requires_full_rewrite: bool = False
        self._session_save_job: str | None = None
        self._single_instance_server: SingleInstanceServer | None = None
        self._ui_dispatcher = UiDispatcher(self)

        # Sürekli Görünüm Sanal Yerleşimi (Fark-Bazlı Görünüm Güncellemesi)
        self._continuous_layout: list[dict] = []
        self._continuous_y_ends: list[int] = []
        self._continuous_total_h: int = 0
        self._continuous_total_w: int = 0
        self._continuous_rendered_set: set[int] = set()
        self._continuous_page_entries: dict[int, dict] = {}
        self._continuous_page_photos: dict[int, ImageTk.PhotoImage] = {}
        self._cont_sync_job: str | None = None
        self._wheel_accum: float = 0.0
        self._last_wheel_flip_ts: float = 0.0

        # Metin Seçim, Taşıma ve Arama Motoru
        self._rendered_pages: list[dict] = []
        self._sel_start_info: tuple[int, int] | None = None
        self._sel_anchor: tuple[int, int] | None = None
        self._press_pos: tuple[float, float, int, int] | None = None
        self._last_sel_range: tuple[int, int, int] | None = None
        self._last_sel_page_and_range: tuple[int, int, int] | None = None
        self._last_sel_spans: list[tuple[int, int, int]] = []
        self._drawn_sel_sig: tuple | None = None
        self._sel_overlay_photo: ImageTk.PhotoImage | None = None
        self._sel_overlay_photos: list[ImageTk.PhotoImage] = []
        self._sel_autoscroll_job: str | None = None
        self._sel_drag_job: str | None = None
        self._pending_drag_xy: tuple[float, float] | None = None
        self._last_drag_xy: tuple[float, float] | None = None
        self.selected_text: str = ""
        self._last_hover_xref: int | None = None
        self._last_hover_link: tuple[int, tuple[float, float, float, float]] | None = None
        self._link_hover_status_active: bool = False
        self._nav_history: list[tuple[int, float]] = []
        self._current_canvas_cursor: str = "xterm"
        self._fs_exit_shown: bool = False
        self._drag_annot: dict | None = None
        self._is_panning: bool = False
        self._space_pan_down: bool = False

        # Arama (Ctrl+F) Durumu
        self._find_matches: list[tuple[int, pymupdf.Rect]] = []
        self._find_current_idx: int = -1
        self._find_bar_visible: bool = False
        self._find_gen: int = 0

        # Açık Baloncuk / Metin Editörü / Yüzen Seçim & Çeviri Referansları
        self._sticky_popup: StickyBubblePopup | None = None
        self._open_sticky_xref: int | None = None
        self._freetext_popup: FreeTextEditorPopup | None = None
        self._inline_edit_popup: InlineTextEditorPopup | None = None
        self._selection_toolbar: SelectionToolbarPopup | None = None
        self._translation_popup: TranslationBubblePopup | None = None
        self._trans_dialog: TranslationSettingsDialog | None = None
        self._print_dialog: PrintDialog | None = None
        self._handwriting_dialog: HandwritingOcrDialog | None = None
        self._compare_dialog: PDFCompareDialog | None = None
        self._ai_summary_dialog: AiSummaryDialog | None = None
        self._widget_popup: InlineWidgetEditorPopup | None = None
        self._snapshot_toast: SnapshotToastPopup | None = None
        self._signature_store = SignatureStore()
        self._pending_stamp_payload: dict | None = None
        self._active_crop_box: dict | None = None
        self._selected_stamp_ref: tuple[int, int] | None = None

        # Hibrit Yapay Zekâ Çeviri Motoru & Önbellek
        self.translation_config = TranslationConfigManager()
        self.translation_cache = TranslationCache()
        self.translator_service = HybridTranslatorService()
        self._trans_cancel_event: threading.Event | None = None
        self._trans_req_gen: int = 0
        self._trans_last_ctx: dict | None = None
        self._ocr_cancel_event: threading.Event | None = None
        self._ocr_gen: int = 0
        self._ocr_running: bool = False
        self._ocr_apply_job: str | None = None

        # Uzaktan Güncelleme Servisi
        self.update_config = UpdateConfigManager()
        self.updater_service = RemoteUpdaterService(self.update_config)
        self._update_dialog: RemoteUpdateDialog | None = None
        self._latest_update_result: UpdateCheckResult | None = None
        self._has_pending_remote_update: bool = False

        # Görsel Önbellekleri ve Zamanlayıcılar
        self._rendered_photos: list[ImageTk.PhotoImage] = []
        self._left_thumbs: dict[int, ImageTk.PhotoImage] = {}
        self._left_thumb_frames: dict[int, tk.Frame] = {}
        self._resize_job: str | None = None
        self._slider_job: str | None = None
        self._last_canvas_size: tuple[int, int] | None = None

        self._tts_engine: WindowsTTSEngine | None = None
        self._tts_bar_visible: bool = False
        self._tts_highlight_spans: list[tuple[int, int, int]] = []
        self._tts_items: list[dict] = []
        self._tts_cur_idx: int = 0
        self._tts_ui_gen: int = 0
        self._startup_jobs: list[str] = []
        self._ipc_poll_job: str | None = None
        self._scroll_restore_job: str | None = None
        self._app_closing: bool = False
        self.tools_window = None

        self._build_top_toolbar()
        self._build_tab_bar()
        self._build_sticky_bar()
        self._build_pen_bar()
        self._build_shape_bar()
        self._build_measure_bar()
        self._build_tts_bar()
        self._build_find_bar()
        self._build_main_split_layout()
        self._build_bottom_status_bar()
        self._build_fullscreen_exit_btn()
        self._build_context_menu()
        self._bind_shortcuts()
        self._sync_sidebar_toggle_buttons()
        self._sync_reading_theme_buttons()
        self._apply_toolbar_layout_mode()

        self.protocol("WM_DELETE_WINDOW", self._on_app_close)
        if sys.platform == "win32":
            self._startup_jobs.append(self.after(200, self._setup_windows_drag_drop))
            self._startup_jobs.append(self.after(750, prewarm_ocr_daemon))
            self._startup_jobs.append(self.after(1400, self._register_shell_pdf_thumbnails_bg))
        self._startup_jobs.append(self.after(400, self._mark_overlay_boot_healthy))
        self._startup_jobs.append(self.after(2200, self._silent_check_updates_on_startup))
        if initial_pdf and os.path.isfile(initial_pdf):
            self._startup_jobs.append(self.after(70, lambda p=initial_pdf: self.load_pdf(p)))
        elif restore_session:
            self._startup_jobs.append(self.after(90, self._restore_workspace_tabs_on_startup))
        if enable_single_instance:
            self._start_single_instance_server()

    def _start_single_instance_server(self):
        if self._single_instance_server is not None:
            return
        srv = SingleInstanceServer(self._on_external_instance_message)
        if srv.start():
            self._single_instance_server = srv
            self._ipc_poll_job = self.after(220, self._poll_ipc_dispatcher_idle)

    def _poll_ipc_dispatcher_idle(self):
        self._ipc_poll_job = None
        if self._app_closing or not self.winfo_exists() or self._single_instance_server is None:
            return
        try:
            if not self._ui_dispatcher._polling and not self._ui_dispatcher._queue.empty():
                self._ui_dispatcher._drain()
        except Exception:
            pass
        try:
            self._ipc_poll_job = self.after(220, self._poll_ipc_dispatcher_idle)
        except Exception:
            self._ipc_poll_job = None

    def _on_external_instance_message(self, cmd: str, path: str):
        self._ui_dispatcher.post(self._handle_external_open_request, cmd, path)

    def _handle_external_open_request(self, cmd: str, path: str):
        if not self.winfo_exists():
            return
        try:
            if self.state() == "iconic":
                self.deiconify()
            self.lift()
            if sys.platform == "win32":
                try:
                    hwnd = ctypes.windll.user32.GetParent(self.winfo_id()) or self.winfo_id()
                    ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass
            self.attributes("-topmost", True)
            self.focus_force()
            self.after(60, lambda: self.attributes("-topmost", False) if self.winfo_exists() else None)
        except Exception:
            pass
        if cmd == "open" and path and os.path.isfile(path):
            # Zaten açık bir sekme ise doğrudan o sekmeye geç
            for tid in self._tab_order:
                t_path = self.doc_path if tid == self._active_tab_id else self._tabs.get(tid, {}).get("doc_path")
                if t_path and is_same_path(t_path, path):
                    self.switch_tab(tid)
                    self.status_label.configure(text=f"Açık sekmeye geçildi: {os.path.basename(path)}")
                    return
            self.load_pdf(path)

    def _mark_overlay_boot_healthy(self):
        if not self.winfo_exists():
            return
        try:
            from pdf_editor.services.updater import mark_overlay_boot_healthy

            mark_overlay_boot_healthy()
        except Exception:
            pass

    def _register_shell_pdf_thumbnails_bg(self):
        if getattr(self, "_app_closing", False) or not self.winfo_exists():
            return

        def _worker():
            try:
                from pdf_editor.services.shell_thumbnail import ensure_pdf_thumbnail_handler_registered

                ensure_pdf_thumbnail_handler_registered(notify_shell=True)
            except Exception:
                pass

        threading.Thread(target=_worker, name="pdfpro-shell-thumb", daemon=True).start()

    def _apply_window_icon(self):
        try:
            ico_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.ico"))
            png_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.png"))
            apply_crisp_window_icon(self, ico_p, png_p, default_children=True)
        except Exception:
            pass
