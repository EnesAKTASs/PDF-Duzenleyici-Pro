"""Üç panelli split düzeni, sağ çalışma/not panelleri ve alt durum/zoom çubuğu."""

from pdf_editor.ui.reader._shared import *  # noqa: F401, F403


class ReaderLayoutMixin:
    """Üç panelli split düzeni, sağ çalışma/not panelleri ve alt durum/zoom çubuğu."""

    # ======================== 3. GENİŞLİĞİ AYARLANABİLİR SPLIT DÜZENİ ========================
    def _build_main_split_layout(self):
        self.paned_window = ttk.PanedWindow(self, orient="horizontal")
        self.paned_window.pack(fill="both", expand=True)

        self.left_sidebar = ctk.CTkFrame(
            self.paned_window,
            width=250,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        self._build_left_sidebar_content()

        self.center_viewer_frame = tk.Frame(self.paned_window, bg=COLORS["border"])
        self.canvas = tk.Canvas(
            self.center_viewer_frame,
            bg=COLORS["bg_card"],
            bd=0,
            highlightthickness=0,
            relief="flat",
            cursor="xterm",
        )
        self.v_scrollbar = ttk.Scrollbar(self.center_viewer_frame, orient="vertical", command=self._on_v_scrollbar_cmd)
        self.h_scrollbar = ttk.Scrollbar(self.center_viewer_frame, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.h_scrollbar.set, yscrollcommand=self._on_canvas_yscroll_set)

        self.v_scrollbar.pack(side="right", fill="y")
        self.h_scrollbar.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.right_panel = ctk.CTkFrame(
            self.paned_window,
            width=372,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        self._build_right_panel_content()

        # Varsayılan olarak hem Gezinme (sol) hem Çalışma Paneli (sağ) kapalı başlar.
        self.paned_window.add(self.center_viewer_frame, weight=1)

        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<ButtonPress-1>", self._on_canvas_left_down)
        self.canvas.bind("<B1-Motion>", self._on_selection_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_selection_end)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)
        self.canvas.bind("<Motion>", self._on_canvas_hover)
        self.canvas.bind("<Button-3>", self._show_context_menu)
        self.canvas.bind("<ButtonPress-2>", self._on_pan_start)
        self.canvas.bind("<B2-Motion>", self._on_pan_move)
        self.canvas.bind("<ButtonRelease-2>", self._on_pan_end)

    def _build_left_sidebar_content(self):
        self.left_tabs = ctk.CTkTabview(
            self.left_sidebar,
            corner_radius=10,
            fg_color=COLORS["bg_surface"],
            segmented_button_fg_color=COLORS["tab_bg"],
            segmented_button_selected_color=COLORS["peach_bg"],
            segmented_button_selected_hover_color=COLORS["peach_hover"],
            segmented_button_unselected_color=COLORS["tab_bg"],
            text_color=COLORS["text_main"],
        )
        self.left_tabs.pack(fill="both", expand=True, padx=6, pady=4)

        self.tab_toc = self.left_tabs.add("  İçindekiler  ")
        self.tab_thumbs = self.left_tabs.add("  Sayfalar  ")

        # İçindekiler filtre + daralt/genişlet çubuğu
        toc_ctrl = ctk.CTkFrame(self.tab_toc, fg_color="transparent")
        toc_ctrl.pack(fill="x", padx=4, pady=(4, 2))

        self.toc_search_var = tk.StringVar(value="")
        self.toc_search_entry = ctk.CTkEntry(
            toc_ctrl,
            textvariable=self.toc_search_var,
            placeholder_text="Başlık filtrele...",
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.toc_search_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.toc_search_entry.bind("<KeyRelease>", self._on_toc_search_key)

        self.btn_toc_expand = ctk.CTkButton(
            toc_ctrl,
            text="▸",
            command=self._toggle_toc_expand_all,
            width=26,
            height=26,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        self.btn_toc_expand.pack(side="right")
        ModernTooltip(self.btn_toc_expand, "Tüm alt başlıkları genişlet / daralt")

        self.lbl_toc_source = ctk.CTkLabel(
            self.tab_toc,
            text="",
            height=16,
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLORS["text_muted"],
        )
        self.lbl_toc_source.pack(fill="x", padx=6, pady=(0, 2))

        self._toc_tree_wrap = tk.Frame(self.tab_toc, bg=COLORS["bg_surface"])
        self._toc_tree_wrap.pack(fill="both", expand=True, padx=2, pady=(0, 2))
        toc_tree_wrap = self._toc_tree_wrap

        style = ttk.Style()
        style.configure(
            "Toc.Treeview",
            font=(FONT_FAMILY, 10),
            rowheight=25,
            background=COLORS["bg_surface"],
            fieldbackground=COLORS["bg_surface"],
            foreground=COLORS["text_main"],
        )
        style.map(
            "Toc.Treeview",
            background=[("selected", COLORS["peach_bg"])],
            foreground=[("selected", COLORS["text_main"])],
        )
        style.configure(
            "Toc.Treeview.Heading",
            font=(FONT_FAMILY, 9, "bold"),
            background=COLORS["bg_card"],
            foreground=COLORS["text_muted"],
        )

        self.toc_tree = ttk.Treeview(
            toc_tree_wrap,
            style="Toc.Treeview",
            columns=("page",),
            selectmode="browse",
            show="tree headings",
        )
        self.toc_tree.heading("#0", text="Başlık", anchor="w")
        self.toc_tree.heading("page", text="S.", anchor="e")
        self.toc_tree.column("#0", width=165, minwidth=110, stretch=True)
        self.toc_tree.column("page", width=42, minwidth=36, stretch=False, anchor="e")

        toc_scroll = ttk.Scrollbar(toc_tree_wrap, orient="vertical", command=self.toc_tree.yview)
        self.toc_tree.configure(yscrollcommand=toc_scroll.set)

        toc_scroll.pack(side="right", fill="y")
        self.toc_tree.pack(side="left", fill="both", expand=True)
        self.toc_tree.bind("<ButtonRelease-1>", self._on_toc_mouse_release)
        self.toc_tree.bind("<Double-1>", self._on_toc_click)
        self.toc_tree.bind("<Return>", self._on_toc_click)
        self.toc_tree.bind("<Button-3>", self._show_toc_context_menu)

        self.thumbs_canvas = tk.Canvas(self.tab_thumbs, bg=COLORS["bg_surface"], bd=0, highlightthickness=0)
        self._thumbs_scroll = ttk.Scrollbar(self.tab_thumbs, orient="vertical", command=self._on_thumbs_scrollbar_cmd)
        self.thumbs_canvas.configure(yscrollcommand=self._on_thumbs_yscroll)

        self.thumbs_inner = tk.Frame(self.thumbs_canvas, bg=COLORS["bg_surface"])
        self._thumbs_window_id = self.thumbs_canvas.create_window((0, 0), window=self.thumbs_inner, anchor="nw")
        self.thumbs_inner.bind("<Configure>", lambda _e: self.thumbs_canvas.configure(scrollregion=self.thumbs_canvas.bbox("all")))
        self.thumbs_canvas.bind(
            "<Configure>",
            lambda e: self.thumbs_canvas.itemconfig(self._thumbs_window_id, width=max(120, e.width)),
        )
        self.thumbs_canvas.bind("<MouseWheel>", self._on_thumbs_wheel)
        self.thumbs_inner.bind("<MouseWheel>", self._on_thumbs_wheel)

        self._thumbs_scroll.pack(side="right", fill="y")
        self.thumbs_canvas.pack(side="left", fill="both", expand=True)

    def _on_thumbs_yscroll(self, first: str, last: str):
        self._thumbs_scroll.set(first, last)
        try:
            if float(last) > 0.80:
                self._load_next_thumbnail_batch()
        except Exception:
            pass

    def _on_thumbs_scrollbar_cmd(self, *args):
        self.thumbs_canvas.yview(*args)
        try:
            if self.thumbs_canvas.yview()[1] > 0.80:
                self._load_next_thumbnail_batch()
        except Exception:
            pass

    def _on_thumbs_wheel(self, event):
        self.thumbs_canvas.yview_scroll(int(-1 * (event.delta / 120)) or (-1 if event.delta > 0 else 1), "units")
        if self.thumbs_canvas.yview()[1] > 0.80:
            self._load_next_thumbnail_batch()
        return "break"

    def _build_right_panel_content(self):
        self.right_tabs = ctk.CTkTabview(
            self.right_panel,
            corner_radius=10,
            fg_color=COLORS["bg_surface"],
            segmented_button_fg_color=COLORS["tab_bg"],
            segmented_button_selected_color=COLORS["peach_bg"],
            segmented_button_selected_hover_color=COLORS["peach_hover"],
            segmented_button_unselected_color=COLORS["tab_bg"],
            text_color=COLORS["text_main"],
            command=self._on_right_tab_changed,
        )
        self.right_tabs.pack(fill="both", expand=True, padx=6, pady=4)

        self.tab_r_pad = self.right_tabs.add("Not Defteri")
        self.tab_r_notes = self.right_tabs.add("Notlar & Özet")
        self.tab_r_terms = self.right_tabs.add("Terim & Geçmiş")
        self.tab_r_ai = self.right_tabs.add("AI Sohbet")
        self.ai_chat_panel = AiChatPanel(self.tab_r_ai, self)

        # 1) Hızlı Not Defteri Sekmesi
        ctk.CTkLabel(
            self.tab_r_pad,
            text="Kişisel Çalışma Notları",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=8, pady=(6, 3))

        pad_top = ctk.CTkFrame(self.tab_r_pad, fg_color="transparent")
        pad_top.pack(fill="x", padx=6, pady=(0, 5))

        ctk.CTkButton(
            pad_top,
            text="📋 Kopyala",
            command=self._copy_notepad_text,
            width=74,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        ).pack(side="left")

        ctk.CTkButton(
            pad_top,
            text="📝 .txt",
            command=lambda: self._export_notepad_dialog(as_markdown=False),
            width=54,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        ).pack(side="right", padx=(3, 0))

        ctk.CTkButton(
            pad_top,
            text="📄 Dışa Aktar (.md)",
            command=lambda: self._export_notepad_dialog(as_markdown=True),
            width=114,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
        ).pack(side="right")

        self.note_box = ctk.CTkTextbox(
            self.tab_r_pad,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color=COLORS["input_bg"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.note_box.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.note_box.insert(
            "1.0",
            "Hızlı Notlar:\n- Değişiklikler Ctrl+S ile asıl PDF üzerine yazılır.\n- Metin kutusu / Yapışkan not modundan çıkmak için ESC'ye basabilirsiniz.",
        )

        # 2) Belgedeki Tüm Notlar, Vurgular & Markdown Dışa Aktarma Sekmesi
        notes_top = ctk.CTkFrame(self.tab_r_notes, fg_color="transparent")
        notes_top.pack(fill="x", padx=6, pady=(6, 4))

        ctk.CTkButton(
            notes_top,
            text="🔄 Yenile",
            command=self._refresh_notes_summary_panel,
            width=66,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        ).pack(side="left")

        ctk.CTkButton(
            notes_top,
            text="📝 .txt",
            command=lambda: self._export_notes_dialog(as_markdown=False),
            width=54,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
        ).pack(side="right", padx=(3, 0))

        ctk.CTkButton(
            notes_top,
            text="📄 Dışa Aktar (.md)",
            command=lambda: self._export_notes_dialog(as_markdown=True),
            width=114,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
        ).pack(side="right")

        self.lbl_notes_count = ctk.CTkLabel(
            self.tab_r_notes,
            text="Henüz belge yüklenmedi",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self.lbl_notes_count.pack(fill="x", padx=8, pady=(0, 4))

        self.notes_list_frame = ctk.CTkScrollableFrame(
            self.tab_r_notes,
            fg_color=COLORS["bg_card"],
            corner_radius=8,
        )
        self.notes_list_frame.pack(fill="both", expand=True, padx=4, pady=(0, 4))

        # 3) Belge Terim Sözlüğü & Çeviri Geçmişi Sekmesi
        ctk.CTkLabel(
            self.tab_r_terms,
            text="Belge Terim Sözlüğü (AI Tutarlılık)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=6, pady=(6, 3))

        gl_add = ctk.CTkFrame(self.tab_r_terms, fg_color="transparent")
        gl_add.pack(fill="x", padx=6, pady=(0, 4))
        self.entry_glossary_src = ctk.CTkEntry(
            gl_add,
            placeholder_text="Kaynak terim...",
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.entry_glossary_src.pack(side="left", fill="x", expand=True, padx=(0, 3))
        self.entry_glossary_tgt = ctk.CTkEntry(
            gl_add,
            placeholder_text="Karşılık...",
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.entry_glossary_tgt.pack(side="left", fill="x", expand=True, padx=(0, 3))
        ctk.CTkButton(
            gl_add,
            text="+",
            width=26,
            height=26,
            corner_radius=6,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._add_glossary_from_panel,
        ).pack(side="right")

        self.glossary_list_frame = ctk.CTkScrollableFrame(
            self.tab_r_terms,
            height=135,
            fg_color=COLORS["bg_card"],
            corner_radius=8,
        )
        self.glossary_list_frame.pack(fill="x", padx=4, pady=(0, 8))

        hist_hdr = ctk.CTkFrame(self.tab_r_terms, fg_color="transparent")
        hist_hdr.pack(fill="x", padx=6, pady=(2, 3))
        ctk.CTkLabel(
            hist_hdr,
            text="Çeviri & Açıklama Geçmişi",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left")
        ctk.CTkButton(
            hist_hdr,
            text="Temizle",
            width=54,
            height=22,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            command=self._clear_translation_history,
        ).pack(side="right")

        self.history_list_frame = ctk.CTkScrollableFrame(
            self.tab_r_terms,
            fg_color=COLORS["bg_card"],
            corner_radius=8,
        )
        self.history_list_frame.pack(fill="both", expand=True, padx=4, pady=(0, 4))

    def _doc_cache_key(self) -> str:
        doc_title = ""
        if self.doc is not None:
            doc_title = (self.doc.metadata or {}).get("title") or ""
        return TranslationCache.normalize_doc_key(self.doc_path, doc_title)

    def _get_cached_document_annotations(self) -> list[dict]:
        if self.doc is None:
            return []
        if self._page_annot_summary_cache is None:
            cache: dict[int, list[dict]] = {}
            for p_i in range(self.total_pages):
                pg = self.doc[p_i]
                cache[p_i] = collect_page_annotation_items(pg, p_i, self._sticky_cache, self._freetext_meta)
                del pg
            self._page_annot_summary_cache = cache
        items: list[dict] = []
        for p_i in range(self.total_pages):
            page_items = self._page_annot_summary_cache.get(p_i)
            if page_items:
                items.extend(page_items)
        return items

    def _on_right_tab_changed(self):
        cur = self.right_tabs.get()
        if self._notes_summary_dirty and cur == "Notlar & Özet":
            self._refresh_notes_summary_panel()
        elif cur == "AI Sohbet" and hasattr(self, "ai_chat_panel"):
            self.ai_chat_panel.refresh_provider_badge()
            self.ai_chat_panel.load_for_active_doc()

    def _refresh_right_panel_tabs(self):
        if str(self.right_panel) not in self.paned_window.panes():
            self._notes_summary_dirty = True
            return
        cur = self.right_tabs.get()
        if cur == "Notlar & Özet":
            self._refresh_notes_summary_panel()
        else:
            self._notes_summary_dirty = True
        if cur == "AI Sohbet" and hasattr(self, "ai_chat_panel"):
            self.ai_chat_panel.refresh_provider_badge()
            self.ai_chat_panel.load_for_active_doc()
        self._refresh_glossary_and_history_panel()

    def _show_toc_context_menu(self, event):
        row_id = self.toc_tree.identify_row(event.y)
        if not row_id:
            return
        self.toc_tree.selection_set(row_id)
        p_idx = self._toc_item_pages.get(row_id)
        if p_idx is None:
            return
        title_txt = str(self.toc_tree.item(row_id, "text") or "").strip()
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=COLORS["bg_surface"],
            fg=COLORS["text_main"],
            activebackground=COLORS["peach_bg"],
            activeforeground=COLORS["text_main"],
            font=(FONT_FAMILY, 10),
        )
        menu.add_command(label=f"Bu Sayfaya Git (S.{p_idx + 1})", command=lambda p=p_idx: self.go_to_page(p))
        menu.add_command(
            label="✨ Bu Bölümü AI ile Özetle",
            command=lambda p=p_idx, t=title_txt: self.summarize_toc_section(p, t),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass

    def _refresh_notes_summary_panel(self):
        self._notes_summary_dirty = False
        for w in self.notes_list_frame.winfo_children():
            w.destroy()
        if self.doc is None:
            self.lbl_notes_count.configure(text="Henüz PDF açık değil")
            return
        items = self._get_cached_document_annotations()
        self.lbl_notes_count.configure(text=f"Toplam {len(items)} not / vurgu bulundu (tıkla → sayfaya git)")
        if not items:
            ctk.CTkLabel(
                self.notes_list_frame,
                text="Bu PDF üzerinde henüz not, metin kutusu veya vurgu bulunmuyor.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color=COLORS["text_muted"],
                wraplength=250,
            ).pack(padx=8, pady=12)
            return

        badge_colors = {
            "ai_sticky": ("#EEF2FF", "#3730A3"),
            "sticky": ("#FEF3C7", "#92400E"),
            "freetext": ("#E0F2FE", "#0369A1"),
            "highlight": ("#FEF08A", "#713F12"),
            "underline": ("#DBEAFE", "#1E3A8A"),
            "strikeout": ("#FEE2E2", "#991B1B"),
            "ink": ("#F3E8FF", "#6B21A8"),
            "shape": ("#E0E7FF", "#3730A3"),
        }
        for item in items:
            bg_c, fg_c = badge_colors.get(item["kind"], (COLORS["sand_bg"], COLORS["text_main"]))
            preview = " ".join(item["text"].split())
            if len(preview) > 110:
                preview = preview[:107] + "..."
            card = ctk.CTkFrame(
                self.notes_list_frame,
                fg_color=COLORS["bg_surface"],
                corner_radius=7,
                border_width=1,
                border_color=COLORS["border"],
            )
            card.pack(fill="x", padx=2, pady=3)
            btn = ctk.CTkButton(
                card,
                text=f"S.{item['page_idx'] + 1} • {item['kind_label']}",
                height=22,
                corner_radius=5,
                anchor="w",
                fg_color=bg_c,
                hover_color=COLORS["peach_hover"],
                text_color=fg_c,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                command=lambda p=item["page_idx"]: self.go_to_page(p),
            )
            btn.pack(fill="x", padx=5, pady=(4, 2))
            lbl = ctk.CTkLabel(
                card,
                text=preview,
                anchor="w",
                justify="left",
                wraplength=260,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                text_color=COLORS["text_main"],
            )
            lbl.pack(fill="x", padx=6, pady=(0, 5))
            lbl.bind("<Button-1>", lambda _e, p=item["page_idx"]: self.go_to_page(p))

    def _export_notes_dialog(self, as_markdown: bool = True):
        if self.doc is None:
            messagebox.showwarning("Uyarı", "Dışa aktarılacak açık bir PDF belgesi yok.")
            return
        items = self._get_cached_document_annotations()
        doc_title = (self.doc.metadata or {}).get("title") or (
            os.path.splitext(os.path.basename(self.doc_path))[0] if self.doc_path else "PDF_Notlari"
        )
        content = format_annotations_export(doc_title, items, as_markdown=as_markdown)
        ext = ".md" if as_markdown else ".txt"
        ftype = [("Markdown Dosyası", "*.md")] if as_markdown else [("Metin Dosyası", "*.txt")]
        out_path = filedialog.asksaveasfilename(
            title="Okuma Notlarını ve Vurguları Dışa Aktar",
            defaultextension=ext,
            initialdir=os.path.dirname(self.doc_path) if self.doc_path else os.path.expanduser("~"),
            initialfile=f"{os.path.splitext(os.path.basename(self.doc_path or 'notlar'))[0]}_notlar{ext}",
            filetypes=ftype,
        )
        if not out_path:
            return
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(content)
        self.status_label.configure(text=f"✓ {len(items)} not ve vurgu dışa aktarıldı: {os.path.basename(out_path)}")

    def _build_notepad_export_content(self, raw_notes: str, as_markdown: bool = True) -> str:
        if self.doc is not None:
            doc_title = (self.doc.metadata or {}).get("title") or (
                os.path.splitext(os.path.basename(self.doc_path))[0] if self.doc_path else "PDF_Belgesi"
            )
        else:
            doc_title = "Kişisel Çalışma Notları"
        if as_markdown:
            return f"# {doc_title} — Kişisel Çalışma Notları\n\n{raw_notes}\n"
        return f"{doc_title} — Kişisel Çalışma Notları\n{'=' * 44}\n\n{raw_notes}\n"

    def _copy_notepad_text(self):
        raw_notes = self.note_box.get("1.0", "end-1c").strip()
        if not raw_notes:
            messagebox.showwarning("Uyarı", "Kopyalanacak kişisel çalışma notu bulunamadı.")
            return
        self.clipboard_clear()
        self.clipboard_append(raw_notes)
        self.status_label.configure(text="✓ Kişisel çalışma notları panoya kopyalandı.")

    def _export_notepad_dialog(self, as_markdown: bool = True, out_path: str | None = None):
        raw_notes = self.note_box.get("1.0", "end-1c").strip()
        if not raw_notes:
            messagebox.showwarning("Uyarı", "Dışa aktarılacak kişisel çalışma notu bulunamadı.")
            return
        base_stem = (
            os.path.splitext(os.path.basename(self.doc_path))[0]
            if (self.doc is not None and self.doc_path)
            else "calisma_notlari"
        )
        ext = ".md" if as_markdown else ".txt"
        ftype = [("Markdown Dosyası", "*.md")] if as_markdown else [("Metin Dosyası", "*.txt")]
        target_path = out_path or filedialog.asksaveasfilename(
            title="Kişisel Çalışma Notlarını Dışa Aktar",
            defaultextension=ext,
            initialdir=os.path.dirname(self.doc_path) if self.doc_path else os.path.expanduser("~"),
            initialfile=f"{base_stem}_kisisel_notlar{ext}",
            filetypes=ftype,
        )
        if not target_path:
            return
        content = self._build_notepad_export_content(raw_notes, as_markdown=as_markdown)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(content)
        self.status_label.configure(text=f"✓ Kişisel çalışma notları dışa aktarıldı: {os.path.basename(target_path)}")

    def _add_glossary_from_panel(self):
        if self.doc is None:
            return
        src = self.entry_glossary_src.get().strip()
        tgt = self.entry_glossary_tgt.get().strip()
        if not src or not tgt:
            return
        self.translation_cache.set_glossary_term(self._doc_cache_key(), src, tgt)
        self.entry_glossary_src.delete(0, "end")
        self.entry_glossary_tgt.delete(0, "end")
        self._refresh_glossary_and_history_panel()
        self.status_label.configure(text=f"✓ Sözlüğe eklendi: {src} → {tgt}")

    def _remove_glossary_entry(self, src_term: str):
        if self.doc is None:
            return
        self.translation_cache.remove_glossary_term(self._doc_cache_key(), src_term)
        self._refresh_glossary_and_history_panel()

    def _clear_translation_history(self):
        if self.doc is None:
            return
        self.translation_cache.clear_history(self._doc_cache_key())
        self._refresh_glossary_and_history_panel()

    def _refresh_glossary_and_history_panel(self):
        for w in self.glossary_list_frame.winfo_children():
            w.destroy()
        for w in self.history_list_frame.winfo_children():
            w.destroy()

        if self.doc is None:
            return
        doc_key = self._doc_cache_key()
        terms = self.translation_cache.get_glossary_terms(doc_key)
        if not terms:
            ctk.CTkLabel(
                self.glossary_list_frame,
                text="Henüz terim eklenmedi.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                text_color=COLORS["text_muted"],
            ).pack(padx=6, pady=6)
        else:
            for src_t, tgt_t in terms:
                row = ctk.CTkFrame(self.glossary_list_frame, fg_color=COLORS["bg_surface"], corner_radius=6)
                row.pack(fill="x", padx=2, pady=2)
                ctk.CTkLabel(
                    row,
                    text=f"{src_t} → {tgt_t}",
                    anchor="w",
                    wraplength=220,
                    font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                    text_color=COLORS["text_main"],
                ).pack(side="left", fill="x", expand=True, padx=6, pady=3)
                ctk.CTkButton(
                    row,
                    text="✕",
                    width=20,
                    height=20,
                    corner_radius=5,
                    fg_color="transparent",
                    hover_color=COLORS["rose_bg"],
                    text_color=COLORS["rose_text"],
                    font=ctk.CTkFont(size=10, weight="bold"),
                    command=lambda s=src_t: self._remove_glossary_entry(s),
                ).pack(side="right", padx=3)

        history = self.translation_cache.get_history(doc_key, limit=30)
        if not history:
            ctk.CTkLabel(
                self.history_list_frame,
                text="Bu belgede henüz çeviri geçmişi yok.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                text_color=COLORS["text_muted"],
            ).pack(padx=6, pady=8)
        else:
            mode_names = {"translate": "Çeviri", "simplify": "Sade", "summarize": "Özet", "explain": "Açıklama"}
            for h in history:
                card = ctk.CTkFrame(
                    self.history_list_frame,
                    fg_color=COLORS["bg_surface"],
                    corner_radius=7,
                    border_width=1,
                    border_color=COLORS["border"],
                )
                card.pack(fill="x", padx=2, pady=3)
                hdr = ctk.CTkFrame(card, fg_color="transparent")
                hdr.pack(fill="x", padx=5, pady=(3, 1))
                ctk.CTkButton(
                    hdr,
                    text=f"S.{h['page_idx'] + 1} • {mode_names.get(h['task_mode'], 'Çeviri')}",
                    height=20,
                    width=110,
                    corner_radius=5,
                    anchor="w",
                    fg_color="#EEF2FF",
                    hover_color="#E0E7FF",
                    text_color="#3730A3",
                    font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                    command=lambda p=h["page_idx"]: self.go_to_page(p),
                ).pack(side="left")
                ctk.CTkButton(
                    hdr,
                    text="📋",
                    width=24,
                    height=20,
                    corner_radius=5,
                    fg_color=COLORS["sand_bg"],
                    hover_color=COLORS["sand_hover"],
                    text_color=COLORS["sand_text"],
                    font=ctk.CTkFont(size=10),
                    command=lambda r=h["result"]: self._copy_translation_text(r),
                ).pack(side="right")

                src_prev = h["source_text"][:70] + ("..." if len(h["source_text"]) > 70 else "")
                res_prev = " ".join(h["result"].split())
                if len(res_prev) > 120:
                    res_prev = res_prev[:117] + "..."
                ctk.CTkLabel(
                    card,
                    text=f"“{src_prev}”\n{res_prev}",
                    anchor="w",
                    justify="left",
                    wraplength=255,
                    font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                    text_color=COLORS["text_main"],
                ).pack(fill="x", padx=6, pady=(1, 4))

    # ======================== 4. ALT DURUM, GÖRÜNÜM & YAKINLAŞTIRMA ÇUBUĞU ========================
    def _build_bottom_status_bar(self):
        self.bottom_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            height=44,
        )
        self.bottom_bar.pack(fill="x", side="bottom")

        # Alt sağ kontrol çubuğu için mevcut 128x128 master görsellerden keskin 22x22 ikonlar üret
        self._bottom_icons: dict[str, ctk.CTkImage] = {}
        for _bk in ("rotate", "mode_single", "mode_double", "mode_continuous"):
            _src_ci = self.icons.get(_bk)
            if _src_ci is not None:
                _mpil = _src_ci.cget("light_image")
                self._bottom_icons[_bk] = ctk.CTkImage(light_image=_mpil, dark_image=_mpil, size=(22, 22))

        # Sağ kontrolleri önce paketleyerek uzun dosya adı / durum metninde sağ barın kaymasını önle
        right_ctrl = ctk.CTkFrame(self.bottom_bar, fg_color="transparent")
        right_ctrl.pack(side="right", padx=12, pady=5)

        left_info = ctk.CTkFrame(self.bottom_bar, fg_color="transparent")
        left_info.pack(side="left", fill="x", expand=True)

        self.lbl_doc_title = ctk.CTkLabel(
            left_info,
            text="Belge seçilmedi",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_muted"],
        )
        self.lbl_doc_title.pack(side="left", padx=(12, 6))

        self.lbl_unsaved = ctk.CTkLabel(
            left_info,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color="#D97706",
        )
        self.lbl_unsaved.pack(side="left", padx=(0, 6))

        self.status_label = ctk.CTkLabel(
            left_info,
            text="Hazır",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_muted"],
        )
        self.status_label.pack(side="left", padx=4)

        self.lbl_credit = ctk.CTkLabel(
            left_info,
            text="Design by EA and Antigravity",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, slant="italic"),
            text_color=COLORS["credit_text"],
        )
        self.lbl_credit.pack(side="right", padx=(8, 10))

        # Sayfa gezinme ve 90° döndürme kontrolleri (sağ alt görünüm ve boyut çubuğunun hemen yanında)
        btn_prev = ctk.CTkButton(
            right_ctrl,
            text="◀",
            command=self.prev_page,
            width=30,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_prev.pack(side="left", padx=(0, 3))
        ModernTooltip(btn_prev, "Önceki Sayfa (Sol Ok / K)", position="top")

        self.entry_page = ctk.CTkEntry(
            right_ctrl,
            width=46,
            height=30,
            justify="center",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.entry_page.pack(side="left", padx=2)
        self.entry_page.insert(0, "0")
        self.entry_page.bind("<Return>", self._on_page_entry_submit)

        self.lbl_page_count = ctk.CTkLabel(
            right_ctrl,
            text="/ 0",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=COLORS["text_muted"],
        )
        self.lbl_page_count.pack(side="left", padx=(3, 4))

        btn_next = ctk.CTkButton(
            right_ctrl,
            text="▶",
            command=self.next_page,
            width=30,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_next.pack(side="left", padx=(0, 4))
        ModernTooltip(btn_next, "Sonraki Sayfa (Sağ Ok / J)", position="top")

        btn_rot = ctk.CTkButton(
            right_ctrl,
            text="",
            image=self._bottom_icons.get("rotate", self.icons["rotate"]),
            command=self.rotate_current_view,
            width=34,
            height=30,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
        )
        btn_rot.pack(side="left", padx=(1, 2))
        ModernTooltip(btn_rot, "Aktif sayfayı 90° sağa döndür", position="top")

        ctk.CTkFrame(right_ctrl, width=1, height=22, fg_color=COLORS["border"]).pack(side="left", padx=7)

        self.btn_mode_single = ctk.CTkButton(
            right_ctrl,
            text="",
            image=self._bottom_icons.get("mode_single", self.icons["mode_single"]),
            width=36,
            height=30,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            command=lambda: self.set_view_mode("single"),
        )
        self.btn_mode_single.pack(side="left", padx=2)
        ModernTooltip(self.btn_mode_single, "Tek Sayfa Görünümü", position="top")

        self.btn_mode_double = ctk.CTkButton(
            right_ctrl,
            text="",
            image=self._bottom_icons.get("mode_double", self.icons["mode_double"]),
            width=36,
            height=30,
            corner_radius=7,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            command=lambda: self.set_view_mode("double"),
        )
        self.btn_mode_double.pack(side="left", padx=2)
        ModernTooltip(self.btn_mode_double, "İkili Sayfa (Kitap Modu)", position="top")

        self.btn_mode_continuous = ctk.CTkButton(
            right_ctrl,
            text="",
            image=self._bottom_icons.get("mode_continuous", self.icons["mode_continuous"]),
            width=36,
            height=30,
            corner_radius=7,
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            command=lambda: self.set_view_mode("continuous"),
        )
        self.btn_mode_continuous.pack(side="left", padx=2)
        ModernTooltip(self.btn_mode_continuous, "Sürekli Kayan Sayfalar", position="top")

        ctk.CTkFrame(right_ctrl, width=1, height=22, fg_color=COLORS["border"]).pack(side="left", padx=8)

        btn_zoom_out = ctk.CTkButton(
            right_ctrl,
            text="−",
            command=self.zoom_out,
            width=30,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_zoom_out.pack(side="left", padx=2)
        ModernTooltip(btn_zoom_out, "Uzaklaştır (Ctrl + Eksi)", position="top")

        self.zoom_slider = ctk.CTkSlider(
            right_ctrl,
            from_=0.25,
            to=5.0,
            number_of_steps=95,
            width=112,
            height=18,
            button_color=COLORS["peach_accent"],
            progress_color=COLORS["peach_border"],
            command=self._on_zoom_slider_change,
        )
        self.zoom_slider.pack(side="left", padx=5)
        self.zoom_slider.set(1.0)
        ModernTooltip(self.zoom_slider, "Yakınlaştırma Ölçeği", position="top")

        btn_zoom_in = ctk.CTkButton(
            right_ctrl,
            text="+",
            command=self.zoom_in,
            width=30,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_zoom_in.pack(side="left", padx=2)
        ModernTooltip(btn_zoom_in, "Yakınlaştır (Ctrl + Artı)", position="top")

        self.lbl_zoom = ctk.CTkLabel(
            right_ctrl,
            text="Sığdır",
            width=50,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_zoom.pack(side="left", padx=(3, 4))

        btn_fit = ctk.CTkButton(
            right_ctrl,
            text="Sığdır",
            command=self.set_fit_to_page,
            width=64,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_fit.pack(side="left", padx=(2, 0))
        self._bottom_sand_btns = [btn_prev, btn_next, btn_rot, btn_zoom_out, btn_zoom_in, btn_fit]
        self._bottom_dividers = getattr(self, "_bottom_dividers", [])
        ModernTooltip(btn_fit, "Sayfayı ekrana sığdırıp ortala", position="top")

    def _sync_view_mode_buttons(self):
        mode_buttons = {
            "single": self.btn_mode_single,
            "double": self.btn_mode_double,
            "continuous": self.btn_mode_continuous,
        }
        for m, btn in mode_buttons.items():
            btn.configure(
                fg_color=COLORS["peach_bg"] if m == self.view_mode else COLORS["sand_bg"],
                border_color=COLORS["peach_border"] if m == self.view_mode else COLORS["sand_border"],
            )
        for m, btn in getattr(self, "_ribbon_mode_btns", {}).items():
            self._style_action_btn(btn, m == self.view_mode, inactive_fg="transparent")

    def set_view_mode(self, mode: str):
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._close_inline_text_editor()
        self.view_mode = mode
        self._sync_view_mode_buttons()
        if mode == "continuous" and self.fit_mode == "page":
            self.fit_mode = "width"
        elif mode != "continuous" and self.fit_mode == "width":
            self.fit_mode = "page"
        self.render_view()
