"""Üst şerit (Ribbon), Dosya menüsü, Son Açılan Dosyalar ve bağlamsal araç çubukları."""

from pdf_editor.ui.reader._shared import *  # noqa: F401, F403


class ReaderToolbarMixin:
    """Üst şerit (Ribbon), Dosya menüsü, Son Açılan Dosyalar ve bağlamsal araç çubukları."""

    # ======================== 1. TEK SIRA ÜST ARAÇ ÇUBUĞU ========================
    def _add_toolbar_sep(self, parent, side: str = "left", padx: int = 6, height: int = 22):
        sep = tk.Frame(parent, width=1, height=height, bg=COLORS["border"], bd=0, highlightthickness=0)
        sep.pack(side=side, padx=padx, pady=6)

    @staticmethod
    def _style_action_btn(btn, active: bool, inactive_fg: str = "transparent", active_style: str = "peach"):
        if active:
            if active_style == "sage":
                fg, hv, bd, tc = COLORS["sage_bg"], COLORS["sage_hover"], COLORS["sage_border"], COLORS["sage_text"]
            elif active_style == "rose":
                fg, hv, bd, tc = COLORS["rose_bg"], COLORS["rose_hover"], COLORS["rose_border"], COLORS["rose_text"]
            else:
                fg, hv, bd, tc = COLORS["peach_bg"], COLORS["peach_hover"], COLORS["peach_border"], COLORS["peach_text"]
            btn.configure(fg_color=fg, hover_color=hv, border_width=1, border_color=bd, text_color=tc)
        else:
            btn.configure(
                fg_color=inactive_fg,
                hover_color=COLORS["tab_hover"] if inactive_fg == "transparent" else COLORS["sand_hover"],
                border_width=0 if inactive_fg == "transparent" else 1,
                border_color=COLORS["border"] if inactive_fg == "transparent" else COLORS["sand_border"],
                text_color=COLORS["text_main"],
            )

    def _make_ribbon_group(self, parent, title: str, has_sep: bool = True) -> ctk.CTkFrame:
        # Tüm şerit kapsayıcılarında açık height=10 verilerek CustomTkinter'ın 200px varsayılan yüksekliği engellenir
        grp_outer = ctk.CTkFrame(parent, height=10, fg_color="transparent")
        grp_outer.pack(side="left", fill="y", padx=(1, 0), pady=2)

        body = ctk.CTkFrame(grp_outer, height=10, fg_color="transparent")
        body.pack(side="left", fill="y", padx=(2, 3))

        tools_row = ctk.CTkFrame(body, height=10, fg_color="transparent")
        tools_row.pack(side="top", fill="both", expand=True)

        lbl_t = ctk.CTkLabel(
            body,
            text=title,
            height=16,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            text_color=COLORS["ribbon_group_title"],
        )
        lbl_t.pack(side="bottom", fill="x", pady=(1, 0))
        if hasattr(self, "_ribbon_grp_labels"):
            self._ribbon_grp_labels.append(lbl_t)

        if has_sep:
            sep_f = tk.Frame(
                grp_outer,
                width=1,
                bg=COLORS["ribbon_sep"],
                bd=0,
                highlightthickness=0,
            )
            sep_f.pack(side="right", fill="y", padx=(7, 5), pady=(6, 6))
            if hasattr(self, "_ribbon_grp_seps"):
                self._ribbon_grp_seps.append(sep_f)

        return tools_row

    def _make_ribbon_big_btn(
        self,
        parent,
        text: str,
        icon_key: str,
        command,
        width: int = 64,
        tooltip: str = "",
        active: bool = False,
    ) -> ctk.CTkButton:
        lg_key = f"lg_{icon_key}"
        img = self.icons.get(lg_key, self.icons[icon_key])
        eff_w = max(width + 2, 58)
        btn = ctk.CTkButton(
            parent,
            text=text,
            image=img,
            compound="top",
            command=command,
            width=eff_w,
            height=68,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )
        btn.pack(side="left", fill="y", padx=1, pady=1)
        self._style_action_btn(btn, active, inactive_fg="transparent")
        if hasattr(self, "_ribbon_action_btns"):
            self._ribbon_action_btns.append(btn)
        if tooltip:
            ModernTooltip(btn, tooltip)
        return btn

    def _make_ribbon_mini_btn(
        self,
        parent,
        text: str,
        icon_key: str,
        command,
        width: int = 86,
        tooltip: str = "",
        active: bool = False,
    ) -> ctk.CTkButton:
        eff_w = max(width + 2, 74)
        btn = ctk.CTkButton(
            parent,
            text=text,
            image=self.icons[icon_key],
            compound="left",
            command=command,
            width=eff_w,
            height=31,
            corner_radius=6,
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
        )
        btn.pack(side="top", fill="x", pady=1)
        self._style_action_btn(btn, active, inactive_fg="transparent")
        if hasattr(self, "_ribbon_action_btns"):
            self._ribbon_action_btns.append(btn)
        if tooltip:
            ModernTooltip(btn, tooltip)
        return btn

    def _build_top_toolbar(self):
        self._ribbon_grp_labels: list[ctk.CTkLabel] = []
        self._ribbon_grp_seps: list[ctk.CTkFrame] = []
        self._ribbon_action_btns: list[ctk.CTkButton] = []

        # 1) Üst Başlık, "Dosya" Açılır Menüsü & Duyarlı İkonlu Sekme Şeridi
        self.ribbon_tabs_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["ribbon_header_bg"],
            border_width=0,
            height=42,
        )
        self.ribbon_tabs_bar.pack(fill="x", side="top")

        self._top_qa_row = ctk.CTkFrame(self.ribbon_tabs_bar, corner_radius=0, fg_color="transparent", height=42)
        self._top_qa_row.pack(side="top", fill="x")

        self._dedicated_tabs_row = ctk.CTkFrame(self.ribbon_tabs_bar, corner_radius=0, fg_color=COLORS["ribbon_tab_row_bg"], height=38)
        self._ribbon_header_layout_mode: str = ""
        self._ribbon_layout_job: str | None = None
        self._file_menu_popup: ctk.CTkFrame | None = None
        self._file_menu_open: bool = False

        # Sol Hızlı Erişim: Aşağı doğru açılan "Dosya ▾" başlığı + Gezinme
        self._qa_left = ctk.CTkFrame(self._top_qa_row, height=34, fg_color="transparent")
        self._qa_left.pack(side="left", fill="y", padx=(8, 4), pady=4)

        qa_font = ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold")

        self.btn_file_menu = ctk.CTkButton(
            self._qa_left,
            text="Dosya  ▾",
            image=self.icons["file_menu"],
            compound="left",
            command=self.toggle_file_menu,
            width=108,
            height=33,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color="#EA580C",
            hover_color="#C2410C",
            border_width=0,
            text_color="#FFFFFF",
        )
        self.btn_file_menu.pack(side="left", padx=(0, 6))
        ModernTooltip(self.btn_file_menu, "Dosya menüsü: Aç, Kaydet, Farklı Kaydet ve araçlar")

        self.btn_toggle_left = ctk.CTkButton(
            self._qa_left,
            text="Gezinme",
            image=self.icons["nav"],
            compound="left",
            command=self.toggle_left_sidebar,
            width=96,
            height=33,
            corner_radius=7,
            font=qa_font,
            fg_color="transparent",
            hover_color=COLORS["ribbon_tab_hover"],
            border_width=0,
            text_color=COLORS["sand_text"],
        )
        self.btn_toggle_left.pack(side="left", padx=(0, 2))
        ModernTooltip(self.btn_toggle_left, "İçindekiler ve sayfa önizlemelerini aç/kapa (F4)")

        self._qa_sep = tk.Frame(self._top_qa_row, width=1, height=22, bg=COLORS["ribbon_sep"], bd=0, highlightthickness=0)
        self._qa_sep.pack(side="left", padx=(4, 6), pady=9)

        # Sağ Sabit Hızlı Araçlar, Uzaktan Güncelleme & Bul Kutusu
        self._qa_right = ctk.CTkFrame(self._top_qa_row, height=34, fg_color="transparent")
        self._qa_right.pack(side="right", fill="y", padx=(4, 8), pady=4)

        self.btn_fullscreen = ctk.CTkButton(
            self._qa_right,
            text="",
            image=self.icons["fullscreen"],
            command=self.toggle_fullscreen,
            width=34,
            height=33,
            corner_radius=7,
            fg_color="transparent",
            hover_color=COLORS["ribbon_tab_hover"],
            border_width=0,
        )
        self.btn_fullscreen.pack(side="right", padx=(2, 0))
        ModernTooltip(self.btn_fullscreen, "Tam Ekran Modu (F11)")

        self.btn_toggle_right = ctk.CTkButton(
            self._qa_right,
            text="Çalışma",
            image=self.icons["notes"],
            compound="left",
            command=self.toggle_right_panel,
            width=92,
            height=33,
            corner_radius=7,
            font=qa_font,
            fg_color="transparent",
            hover_color=COLORS["ribbon_tab_hover"],
            border_width=0,
            text_color=COLORS["sand_text"],
        )
        self.btn_toggle_right.pack(side="right", padx=2)
        ModernTooltip(self.btn_toggle_right, "Not defteri ve çalışma panelini aç/kapa (F8)")

        self.btn_tools_top = ctk.CTkButton(
            self._qa_right,
            text="Araçlar",
            image=self.icons["tools"],
            compound="left",
            command=self.open_pdf_tools_window,
            width=88,
            height=33,
            corner_radius=7,
            font=qa_font,
            fg_color=COLORS["tools_bg"],
            hover_color=COLORS["tools_hover"],
            border_width=1,
            border_color=COLORS["tools_border"],
            text_color=COLORS["tools_text"],
        )
        self.btn_tools_top.pack(side="right", padx=2)
        ModernTooltip(self.btn_tools_top, "Birleştirme, sayfa düzenleme, küçültme, görsel/Word/OCR dönüştürücü ve filigran")

        self.btn_check_updates = ctk.CTkButton(
            self._qa_right,
            text="Güncelle",
            image=self.icons["update"],
            compound="left",
            command=self.open_update_dialog,
            width=96,
            height=33,
            corner_radius=7,
            font=qa_font,
            fg_color=COLORS["update_btn_bg"],
            hover_color=COLORS["update_btn_hover"],
            border_width=1,
            border_color=COLORS["update_btn_border"],
            text_color=COLORS["update_btn_text"],
        )
        self.btn_check_updates.pack(side="right", padx=2)
        ModernTooltip(self.btn_check_updates, "Güncellemeleri Denetle: Yeni sürümü uzaktan kontrol et ve tek tıkla indir")

        self.btn_find = ctk.CTkButton(
            self._qa_right,
            text="Bul...",
            image=self.icons["search"],
            compound="left",
            command=self.toggle_find_bar,
            width=86,
            height=33,
            corner_radius=7,
            anchor="w",
            font=qa_font,
            fg_color=COLORS["find_bg"],
            hover_color=COLORS["tab_hover"],
            border_width=1,
            border_color=COLORS["find_border"],
            text_color=COLORS["find_text"],
        )
        self.btn_find.pack(side="right", padx=(2, 3))
        ModernTooltip(self.btn_find, "Belgede Metin Ara (Ctrl+F)")

        # Sade Tek Satır Görünüm Kapsayıcısı (ilk versiyonlardaki tek satır kompakt bar)
        self._compact_tools_host = ctk.CTkFrame(self.ribbon_tabs_bar, height=34, fg_color="transparent")
        self._build_compact_toolbar_contents()

        # Klasik Foxit / PDF-XChange İkonlu Altı Açık Klasör Sekmeleri
        self._tabs_host = ctk.CTkFrame(self.ribbon_tabs_bar, height=36, fg_color="transparent")
        self._tabs_host.pack(in_=self._top_qa_row, side="left", fill="y", pady=(6, 0))
        self._tabs_host.bind("<Leave>", lambda _e: self._schedule_hide_ribbon_flyout(), add="+")

        self.ribbon_tab_btns: dict[str, ctk.CTkButton] = {}
        self._ribbon_tab_wrappers: dict[str, tuple[ctk.CTkFrame, ctk.CTkFrame]] = {}
        self._ribbon_tab_full_specs = {
            "home": ("Giriş", 84),
            "comment": ("Yorum & Not", 118),
            "forms": ("Form & İmza", 120),
            "draw": ("Çizim & Şekil", 122),
            "view": ("Görünüm", 100),
            "ai": ("Yapay Zekâ", 116),
        }
        self._ribbon_tab_compact_specs = {
            "home": ("Giriş", 76),
            "comment": ("Yorum", 80),
            "forms": ("İmza", 76),
            "draw": ("Çizim", 78),
            "view": ("Görünüm", 88),
            "ai": ("AI", 76),
        }
        tab_icons = {
            "home": self.icons["tab_home"],
            "comment": self.icons["tab_comment"],
            "forms": self.icons["tab_forms"],
            "draw": self.icons["tab_draw"],
            "view": self.icons["tab_view"],
            "ai": self.icons["tab_ai"],
        }
        for key, label in RIBBON_TAB_SPECS:
            full_lbl, full_w = self._ribbon_tab_full_specs.get(key, (label, 102))
            wrap = ctk.CTkFrame(self._tabs_host, width=full_w, height=36, corner_radius=0, fg_color="transparent")
            wrap.pack(side="left", fill="y", padx=(0, 3))
            accent = ctk.CTkFrame(wrap, width=10, height=3, corner_radius=0, fg_color="transparent")
            accent.pack(side="top", fill="x")
            tb = ctk.CTkButton(
                wrap,
                text=full_lbl,
                image=tab_icons.get(key),
                compound="left",
                width=full_w,
                height=33,
                corner_radius=0,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
                command=lambda k=key: self.select_ribbon_tab(k),
            )
            tb.pack(side="bottom")
            tb.bind("<Enter>", lambda _e, k=key: self._on_ribbon_tab_hover(k), add="+")
            tb.bind("<Leave>", lambda _e: self._schedule_hide_ribbon_flyout(), add="+")
            self.ribbon_tab_btns[key] = tb
            self._ribbon_tab_wrappers[key] = (wrap, accent)
        self._tabs_host.lift()

        # Aşağı Doğru Genişleyen "Dosya" Açılır Menüsü (Aç / Kaydet / Farklı Kaydet / Araçlar / Güncelle)
        self._build_file_dropdown_menu()

        # 2) İkinci Satır: Klasik Masaüstü Şerit Gövdesi (Tam boy hizalı + yatay kaydırma destekli)
        self.toolbar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["ribbon_body_bg"],
            border_width=0,
            height=102,
        )
        self.toolbar.pack(fill="x", side="top")
        self.toolbar.pack_propagate(False)
        self._toolbar_bottom_line = tk.Frame(self.toolbar, height=1, bg=COLORS["ribbon_sep"], bd=0, highlightthickness=0)
        self._toolbar_bottom_line.pack(side="bottom", fill="x")

        # Şerit sağ kenarı: Kayan Panel / Sabitleme (Pin) düğmesi
        self._ribbon_right_ctrl = ctk.CTkFrame(self.toolbar, width=34, height=90, corner_radius=0, fg_color="transparent")
        self._ribbon_right_ctrl.pack(side="right", fill="y", padx=(2, 6), pady=4)
        self.btn_ribbon_pin = ctk.CTkButton(
            self._ribbon_right_ctrl,
            text="",
            image=self.icons["pin_on"],
            width=28,
            height=28,
            corner_radius=7,
            fg_color="transparent",
            hover_color=COLORS["tab_hover"],
            border_width=0,
            command=self.toggle_ribbon_pinned,
        )
        self.btn_ribbon_pin.pack(side="bottom", pady=(0, 2))
        self._ribbon_pin_tip = ModernTooltip(
            self.btn_ribbon_pin,
            "Şeridi Sabitle / Otomatik Gizle (Ctrl+F1): Sabit değilken fareyi çekince gizlenir",
        )
        self.toolbar.bind("<Enter>", lambda _e: self._cancel_hide_ribbon_flyout(), add="+")
        self.toolbar.bind("<Leave>", lambda _e: self._schedule_hide_ribbon_flyout(), add="+")

        self._btn_rib_scroll_l = ctk.CTkButton(
            self.toolbar,
            text="‹",
            width=22,
            height=90,
            corner_radius=4,
            font=ctk.CTkFont(family=FONT_FAMILY, size=17, weight="bold"),
            fg_color=COLORS["bg_card"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_muted"],
            command=lambda: self._scroll_ribbon_horizontal(-140),
        )
        self._btn_rib_scroll_r = ctk.CTkButton(
            self.toolbar,
            text="›",
            width=22,
            height=90,
            corner_radius=4,
            font=ctk.CTkFont(family=FONT_FAMILY, size=17, weight="bold"),
            fg_color=COLORS["bg_card"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_muted"],
            command=lambda: self._scroll_ribbon_horizontal(140),
        )

        self._ribbon_canvas = tk.Canvas(
            self.toolbar,
            bg=COLORS["ribbon_body_bg"],
            bd=0,
            highlightthickness=0,
            height=101,
        )
        self._ribbon_canvas.pack(side="left", fill="both", expand=True)
        self._ribbon_inner = ctk.CTkFrame(self._ribbon_canvas, height=100, corner_radius=0, fg_color=COLORS["ribbon_body_bg"])
        self._ribbon_canvas_win = self._ribbon_canvas.create_window(
            (0, 0), window=self._ribbon_inner, anchor="nw", height=100
        )

        self._ribbon_inner.bind("<Configure>", lambda _e: self._update_ribbon_scroll_controls())
        self._ribbon_canvas.bind("<Configure>", self._on_ribbon_canvas_configure)
        self.ribbon_tabs_bar.bind("<Configure>", self._on_ribbon_header_configure)
        self.bind("<ButtonPress-1>", self._on_global_left_press_for_menus, add="+")

        self._ribbon_panels: dict[str, ctk.CTkFrame] = {}
        self._ribbon_mode_btns: dict[str, ctk.CTkButton] = {}
        self.shape_tool_btns: dict[str, ctk.CTkButton] = {}
        self._home_shape_mini_btns: dict[str, ctk.CTkButton] = {}
        self._draw_pen_btn: ctk.CTkButton | None = None
        self._comment_tool_btns: dict[str, ctk.CTkButton] = {}
        self._form_tool_btns: dict[str, ctk.CTkButton] = {}
        self._home_snap_btn: ctk.CTkButton | None = None
        self._translate_cfg_btns: list[ctk.CTkButton] = []

        self._build_ribbon_home_tab()
        self._build_ribbon_comment_tab()
        self._build_ribbon_forms_tab()
        self._build_ribbon_draw_tab()
        self._build_ribbon_view_tab()
        self._build_ribbon_ai_tab()
        self.select_ribbon_tab("home", show_flyout=False)
        self._sync_pin_and_mode_buttons()
        self._startup_jobs.append(self.after(30, self._sync_responsive_ribbon_header))

    def _build_file_dropdown_menu(self):
        self._file_menu_popup = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
            width=266,
            height=10,
        )
        inner = ctk.CTkFrame(self._file_menu_popup, height=10, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=7, pady=7)

        def _run_and_close(fn):
            def _wrapped():
                self.close_file_menu()
                fn()
            return _wrapped

        def _make_menu_row(
            text: str,
            icon_key: str,
            command,
            shortcut: str = "",
            text_color: str = COLORS["text_main"],
            hover_color: str = COLORS["peach_bg"],
            fg_color: str = "transparent",
        ) -> ctk.CTkButton:
            row = ctk.CTkFrame(inner, height=36, fg_color="transparent")
            row.pack(fill="x", pady=1)
            btn = ctk.CTkButton(
                row,
                text=text,
                image=self.icons[icon_key],
                compound="left",
                command=_run_and_close(command),
                width=248,
                height=34,
                corner_radius=7,
                anchor="w",
                font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
                fg_color=fg_color,
                hover_color=hover_color,
                text_color=text_color,
            )
            btn.pack(fill="x")
            if shortcut:
                sc_lbl = ctk.CTkLabel(
                    row,
                    text=shortcut,
                    height=18,
                    font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                    text_color=COLORS["text_muted"],
                    fg_color="transparent",
                )
                sc_lbl.place(relx=1.0, rely=0.5, x=-10, anchor="e")
            return btn

        self.btn_open_top = _make_menu_row(
            "Aç", "open", self.open_pdf_dialog, shortcut="Ctrl+O", text_color=COLORS["peach_text"], hover_color=COLORS["peach_bg"]
        )
        self.btn_save_pdf = _make_menu_row(
            "Kaydet", "save", self.save_pdf_inplace, shortcut="Ctrl+S", text_color=COLORS["sage_text"], hover_color=COLORS["sage_hover"]
        )
        self.btn_save_as = _make_menu_row(
            "Farklı Kaydet", "save_as", self.save_pdf_as, shortcut="Ctrl+Shift+S", text_color=COLORS["text_main"], hover_color=COLORS["tab_hover"]
        )
        self.btn_print_menu = _make_menu_row(
            "Yazdır", "print", self.open_print_dialog, shortcut="Ctrl+P", text_color=COLORS["text_main"], hover_color=COLORS["tab_hover"]
        )

        tk.Frame(inner, height=1, bg=COLORS["border"], bd=0, highlightthickness=0).pack(fill="x", padx=6, pady=6)

        _make_menu_row(
            "PDF Araçları (Birleştir / OCR)", "tools", self.open_pdf_tools_window,
            text_color=COLORS["tools_text"], hover_color=COLORS["tools_bg"],
        )
        _make_menu_row(
            "PDF Şifrele / Parola Kaldır", "pdf_security", self.open_pdf_security_tool,
            text_color=COLORS["text_main"], hover_color=COLORS["tab_hover"],
        )
        _make_menu_row(
            "İki PDF Karşılaştır", "pdf_compare", self.open_pdf_compare_dialog,
            shortcut="Ctrl+Shift+D", text_color=COLORS["text_main"], hover_color=COLORS["tab_hover"],
        )
        _make_menu_row(
            "Güncellemeleri Denetle", "update", self.open_update_dialog,
            text_color=COLORS["update_btn_text"], hover_color=COLORS["update_btn_bg"],
        )
        is_compact_m = getattr(self, "_ui_toolbar_mode", "standard") == "compact"
        self._btn_file_toolbar_mode = _make_menu_row(
            "Standart Şerit Görünümü" if is_compact_m else "Sade Tek Satır Görünüm",
            "layout_ribbon" if is_compact_m else "layout_compact",
            lambda: self.set_toolbar_mode("standard" if getattr(self, "_ui_toolbar_mode", "standard") == "compact" else "compact"),
            text_color=COLORS["text_main"],
            hover_color=COLORS["tab_hover"],
        )

        tk.Frame(inner, height=1, bg=COLORS["border"], bd=0, highlightthickness=0).pack(fill="x", padx=6, pady=6)

        ctk.CTkLabel(
            inner,
            text="Son Açılan Dosyalar",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=10, pady=(0, 3))
        self._recent_menu_container = ctk.CTkFrame(inner, fg_color="transparent")
        self._recent_menu_container.pack(fill="x", padx=2, pady=(0, 2))

        tk.Frame(inner, height=1, bg=COLORS["border"], bd=0, highlightthickness=0).pack(fill="x", padx=6, pady=6)

        self._btn_file_close_tab = _make_menu_row(
            "Aktif Sekmeyi Kapat", "close_tab", lambda: self.close_tab(self._active_tab_id) if self._active_tab_id else None,
            text_color="#991B1B", hover_color="#FEE2E2",
        )

    def _populate_recent_files_menu(self):
        cont = getattr(self, "_recent_menu_container", None)
        if cont is None or not cont.winfo_exists():
            return
        for w in cont.winfo_children():
            w.destroy()
        recent_items = self._session_mgr.list_recent_files(limit=6, existing_only=True)
        if not recent_items:
            ctk.CTkLabel(
                cont,
                text="Henüz kayıtlı dosya yok",
                font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                text_color=COLORS["text_muted"],
                anchor="w",
            ).pack(fill="x", padx=10, pady=3)
            return

        def _open_recent(path_str: str):
            self.close_file_menu()
            if os.path.isfile(path_str):
                self.load_pdf(path_str)
            else:
                self._session_mgr.remove_recent_file(path_str)

        for item in recent_items:
            p = item["path"]
            name = item.get("name") or os.path.basename(p)
            short = name if len(name) <= 24 else name[:21] + "..."
            pg_num = int(item.get("page", 0)) + 1
            lbl = f"{short}  (S.{pg_num})"
            btn = ctk.CTkButton(
                cont,
                text=lbl,
                image=self.icons.get("recent"),
                compound="left",
                command=lambda fp=p: _open_recent(fp),
                width=244,
                height=28,
                corner_radius=6,
                anchor="w",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                fg_color="transparent",
                hover_color=COLORS["tab_hover"],
                text_color=COLORS["text_main"],
            )
            btn.pack(fill="x", pady=1)

    def open_file_menu(self):
        if self._file_menu_popup is None or not self.winfo_exists():
            return
        self._populate_recent_files_menu()
        self.update_idletasks()
        try:
            scale = max(1.0, float(self._get_widget_scaling()))
        except Exception:
            scale = 1.0
        bx = self.btn_file_menu.winfo_rootx() - self.winfo_rootx()
        by = (self.btn_file_menu.winfo_rooty() - self.winfo_rooty()) + self.btn_file_menu.winfo_height() + 2
        px = max(6, int(round(bx / scale)))
        py = max(36, int(round(by / scale)))
        self._btn_file_close_tab.configure(state="normal" if self._active_tab_id else "disabled")
        self._file_menu_popup.place(x=px, y=py)
        self._file_menu_popup.lift()
        self._file_menu_open = True
        self.btn_file_menu.configure(fg_color="#C2410C")

    def close_file_menu(self):
        if not self._file_menu_open or self._file_menu_popup is None:
            return
        self._file_menu_popup.place_forget()
        self._file_menu_open = False
        if self.btn_file_menu.winfo_exists():
            self.btn_file_menu.configure(fg_color="#EA580C")

    def toggle_file_menu(self):
        if self._file_menu_open:
            self.close_file_menu()
        else:
            self.open_file_menu()

    def _on_global_left_press_for_menus(self, event):
        w = getattr(event, "widget", None)
        if getattr(self, "_ribbon_flyout_open", False) and not getattr(self, "_ribbon_pinned", True):
            cur_r = w
            inside_rib = False
            while cur_r is not None:
                if cur_r is self.toolbar or cur_r is self._tabs_host:
                    inside_rib = True
                    break
                cur_r = getattr(cur_r, "master", None)
            if not inside_rib:
                self._hide_ribbon_flyout()

        if not self._file_menu_open or self._file_menu_popup is None:
            return
        cur = w
        while cur is not None:
            if cur is self._file_menu_popup or cur is self.btn_file_menu:
                return
            cur = getattr(cur, "master", None)
        self.close_file_menu()

    def _build_ribbon_home_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["home"] = panel

        # Grup 1: Gezinti & Seçim
        g_nav = self._make_ribbon_group(panel, "Araçlar")
        self.btn_tool_select = self._make_ribbon_big_btn(
            g_nav, "Seç", "cursor", lambda: self.set_interaction_mode("select"),
            width=58, tooltip="Metin seç; bağlantıları aç, kutu veya notu sürükle", active=True,
        )
        self._make_ribbon_big_btn(
            g_nav, "Geri Dön", "back_nav", self._navigate_back_link,
            width=68, tooltip="Bağlantı/İçindekiler atlamasından önceki konuma dön (Alt+Sol)",
        )
        self._home_snap_btn = self._make_ribbon_big_btn(
            g_nav, "Ekran\nKırp", "snapshot", lambda: self.set_interaction_mode("snapshot"),
            width=62, tooltip="Sayfadan seçilen alanı 300 DPI görüntü olarak panoya kopyala",
        )
        self.btn_print_ribbon = self._make_ribbon_big_btn(
            g_nav, "Yazdır", "print", self.open_print_dialog,
            width=58, tooltip="Belgeyi kablolu/ağ yazıcısına veya PDF yazıcıya yazdır (Ctrl+P)",
        )
        quick_col = ctk.CTkFrame(g_nav, height=10, fg_color="transparent")
        quick_col.pack(side="left", padx=(2, 1), pady=1)
        self._home_table_btn = self._make_ribbon_mini_btn(
            quick_col, "Tablo → Excel", "table_excel", self.start_table_crop_mode,
            width=106, tooltip="Ekran kırp gibi tablo alanını fareyle seçip Excel (.xlsx) veya CSV'ye dönüştür",
        )
        self._make_ribbon_mini_btn(
            quick_col, "Sesli Oku", "tts_read", self.open_read_aloud_bar,
            width=106, tooltip="Akıcı Windows / Doğal AI sesli okuma ile sayfayı veya seçimi dinle",
        )

        # Grup 2: Metin, Not & İşaretleme
        g_txt = self._make_ribbon_group(panel, "Düzenle & Not")
        self.btn_tool_edit_text = self._make_ribbon_big_btn(
            g_txt, "Metni\nDüzenle", "edit_text", lambda: self.set_interaction_mode("edit_text"),
            width=70, tooltip="Sayfadaki mevcut satır/cümleye tıklayıp doğrudan değiştir (ESC ile çık)",
        )
        self.btn_tool_freetext = self._make_ribbon_big_btn(
            g_txt, "Metin\nKutusu", "textbox", lambda: self.set_interaction_mode("freetext"),
            width=68, tooltip="Sayfada istediğin yere serbest metin kutusu ekle",
        )
        self.btn_tool_sticky = self._make_ribbon_big_btn(
            g_txt, "Yapışkan\nNot", "sticky", lambda: self.set_interaction_mode("sticky"),
            width=70, tooltip="Sayfaya renkli yapışkan not ekle (ESC ile çık)",
        )
        mk_col = ctk.CTkFrame(g_txt, height=10, fg_color="transparent")
        mk_col.pack(side="left", padx=(3, 1), pady=1)
        self._make_ribbon_mini_btn(
            mk_col, "Vurgula", "markup_highlight", lambda: self._apply_selection_markup("highlight"),
            width=92, tooltip="Seçili metni fosforlu kalemle vurgula",
        )
        self._make_ribbon_mini_btn(
            mk_col, "Altını Çiz", "markup_underline", lambda: self._apply_selection_markup("underline"),
            width=92, tooltip="Seçili metnin altını çiz",
        )

        # Grup 3: Çizim & Geometrik Şekiller (Foxit mini ızgara + Büyük Kalem)
        g_draw = self._make_ribbon_group(panel, "Çizim & Şekil")
        self.btn_tool_pen = self._make_ribbon_big_btn(
            g_draw, "Kalem", "pen", lambda: self.set_interaction_mode("pen"),
            width=60, tooltip="Kalem: Farklı uç tipi, kalınlık ve renklerle serbest çizim yap",
        )
        shape_grid = ctk.CTkFrame(g_draw, height=10, fg_color="transparent")
        shape_grid.pack(side="left", padx=(3, 2), pady=2)
        for idx, (s_key, _s_lbl, s_tip) in enumerate(SHAPE_TOOL_SPECS):
            r_i, c_i = divmod(idx, 3)
            sb_mini = ctk.CTkButton(
                shape_grid,
                text="",
                image=self.icons[f"shape_{s_key}"],
                command=lambda k=s_key: self.set_shape_tool(k),
                width=30,
                height=29,
                corner_radius=6,
            )
            sb_mini.grid(row=r_i, column=c_i, padx=1, pady=1)
            self._style_action_btn(sb_mini, False, inactive_fg="transparent")
            ModernTooltip(sb_mini, s_tip)
            self._home_shape_mini_btns[s_key] = sb_mini

        self.btn_home_eraser = self._make_ribbon_big_btn(
            g_draw, "Silgi", "eraser", self.toggle_pen_eraser,
            width=52, tooltip="Çizim, şekil veya ok üzerine tıklayıp sil",
        )
        act_col = ctk.CTkFrame(g_draw, height=10, fg_color="transparent")
        act_col.pack(side="left", padx=(2, 0), pady=1)
        self._make_ribbon_mini_btn(
            act_col, "Geri Al", "undo", self.undo,
            width=74, tooltip="Son işlemi geri al (Ctrl+Z)",
        )
        self._make_ribbon_mini_btn(
            act_col, "Yinele", "redo", self.redo,
            width=74, tooltip="Geri alınan işlemi yinele (Ctrl+Y)",
        )

        # Grup 4: Görünüm & Sayfa
        g_view = self._make_ribbon_group(panel, "Sayfa Görünümü")
        self._make_ribbon_big_btn(
            g_view, "Sayfaya\nSığdır", "fit_page", self.set_fit_to_page,
            width=66, tooltip="Sayfayı ekrana sığdırıp ortala (Ctrl+0)",
        )
        self._make_ribbon_big_btn(
            g_view, "Genişliğe\nSığdır", "fit_width", self.set_fit_to_width,
            width=72, tooltip="Sayfayı pencere genişliğine sığdır",
        )
        zm_col = ctk.CTkFrame(g_view, height=10, fg_color="transparent")
        zm_col.pack(side="left", padx=(2, 2), pady=1)
        self._make_ribbon_mini_btn(
            zm_col, "Yakınlaş", "zoom_in", self.zoom_in,
            width=88, tooltip="Yakınlaştır (Ctrl+Artı)",
        )
        self._make_ribbon_mini_btn(
            zm_col, "Uzaklaş", "zoom_out", self.zoom_out,
            width=88, tooltip="Uzaklaştır (Ctrl+Eksi)",
        )
        self._make_ribbon_big_btn(
            g_view, "Döndür", "rotate", self.rotate_current_view,
            width=62, tooltip="Aktif sayfayı 90° sağa döndür",
        )
        self._make_ribbon_big_btn(
            g_view, "İki PDF\nKarşılaştır", "pdf_compare", self.open_pdf_compare_dialog,
            width=74, tooltip="İki PDF dosyasını yan yana görsel ve metin farklarıyla karşılaştır (Ctrl+Shift+D)",
        )

        # Grup 5: Yapay Zekâ
        g_ai = self._make_ribbon_group(panel, "Yapay Zekâ", has_sep=False)
        self._make_ribbon_big_btn(
            g_ai, "AI\nSohbet", "ai_chat", self.open_ai_chat_panel,
            width=64, tooltip="Belgeyle kaynaklı sohbet panelini aç (tıklanabilir [S.N] atıflarla)",
        )
        self._make_ribbon_big_btn(
            g_ai, "AI\nÇevir", "translate", self.translate_current_selection,
            width=62, tooltip="Seçili metni Yapay Zekâ ile bağlamsal çevir (Ctrl+T)",
        )
        self._home_hw_btn = self._make_ribbon_big_btn(
            g_ai, "El Yazısı\nOCR", "handwriting_ocr", self.start_handwriting_crop_mode,
            width=68, tooltip="El yazısı notları AI ile seçip düz metne çevir (Ctrl+Shift+H)",
        )
        self.btn_translate_cfg = self._make_ribbon_big_btn(
            g_ai, "AI\nAyarları", "translate", self.open_translation_settings,
            width=68, tooltip="Yapay Zekâ Ayarları (API Key / Ollama / Model)", active=False,
        )
        self._translate_cfg_btns.append(self.btn_translate_cfg)
        self._sync_translate_cfg_btn_styles()

    def _build_ribbon_comment_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["comment"] = panel

        g_note = self._make_ribbon_group(panel, "Not & Metin")
        for m_key, m_lbl, icon_k, tip_txt in (
            ("sticky", "Yapışkan\nNot", "sticky", "Sayfaya renkli yapışkan not ekle"),
            ("freetext", "Metin\nKutusu", "textbox", "Sayfaya serbest metin kutusu ekle"),
            ("edit_text", "Metni\nDüzenle", "edit_text", "Mevcut PDF metnine tıklayıp doğrudan düzenle"),
        ):
            cb = self._make_ribbon_big_btn(
                g_note, m_lbl, icon_k, lambda m=m_key: self.set_interaction_mode(m),
                width=70, tooltip=tip_txt,
            )
            self._comment_tool_btns[m_key] = cb

        g_mk = self._make_ribbon_group(panel, "Metin İşaretleri")
        self._make_ribbon_big_btn(
            g_mk, "Vurgula", "markup_highlight", lambda: self._apply_selection_markup("highlight"),
            width=68, tooltip="Seçili metni fosforlu kalemle vurgula",
        )
        self._make_ribbon_big_btn(
            g_mk, "Altını\nÇiz", "markup_underline", lambda: self._apply_selection_markup("underline"),
            width=64, tooltip="Seçili metnin altını çiz",
        )
        self._make_ribbon_big_btn(
            g_mk, "Üstünü\nÇiz", "markup_strikeout", lambda: self._apply_selection_markup("strikeout"),
            width=64, tooltip="Seçili metnin üstünü çiz",
        )

        g_ai = self._make_ribbon_group(panel, "Yapay Zekâ Çeviri")
        self._make_ribbon_big_btn(
            g_ai, "AI Çevir\n(Ctrl+T)", "translate", self.translate_current_selection,
            width=76, tooltip="Seçili metni Yapay Zekâ ile çevir",
        )
        btn_c_cfg = self._make_ribbon_big_btn(
            g_ai, "AI\nAyarları", "translate", self.open_translation_settings,
            width=70, tooltip="Yapay Zekâ Çeviri Ayarları (API Key / Ollama / Model)",
        )
        self._translate_cfg_btns.append(btn_c_cfg)
        self._sync_translate_cfg_btn_styles()

        g_ocr = self._make_ribbon_group(panel, "Metin Tanıma (OCR)")
        self._make_ribbon_big_btn(
            g_ocr, "Sayfaya\nOCR", "ocr", lambda: self.run_reader_ocr(all_pages=False),
            width=68, tooltip="Windows yerleşik OCR ile taranmış aktif sayfaya seçilebilir/aranabilir metin katmanı ekle",
        )
        ocr_col = ctk.CTkFrame(g_ocr, height=10, fg_color="transparent")
        ocr_col.pack(side="left", padx=(2, 0), pady=1)
        self._make_ribbon_mini_btn(
            ocr_col, "Tüm Belge OCR", "ocr", lambda: self.run_reader_ocr(all_pages=True),
            width=114, tooltip="Belgedeki taranmış sayfalara toplu Windows OCR uygula",
        )
        self._make_ribbon_mini_btn(
            ocr_col, "OCR → Metin", "export_doc", lambda: self.run_reader_ocr(all_pages=True, export_txt=True),
            width=114, tooltip="Taranmış belgeden OCR ile metin çıkarıp .txt olarak kaydet",
        )
        self._comment_hw_btn = self._make_ribbon_big_btn(
            g_ocr, "El Yazısı\nSeç & Çevir", "handwriting_ocr", self.start_handwriting_crop_mode,
            width=78, tooltip="El yazısı alanını çizerek seç ve mevcut AI anahtarınla düz metne çevir (Ctrl+Shift+H)",
        )
        hw_col = ctk.CTkFrame(g_ocr, height=10, fg_color="transparent")
        hw_col.pack(side="left", padx=(2, 0), pady=1)
        self._make_ribbon_mini_btn(
            hw_col, "Sayfa El Yazısı (AI)", "handwriting_ocr", lambda: self.open_handwriting_ocr_dialog(auto_start=True),
            width=126, tooltip="Aktif sayfayı veya seçilen sayfa aralığını AI ile el yazısı OCR yap",
        )
        self._make_ribbon_mini_btn(
            hw_col, "AI Ayarları", "translate", self.open_translation_settings,
            width=126, tooltip="El yazısı OCR ve çeviri için AI API anahtarını ayarla",
        )

        g_exp = self._make_ribbon_group(panel, "Yönetim & Dışa Aktar", has_sep=False)
        self._make_ribbon_big_btn(
            g_exp, "Notları\nAktar (.md)", "export_doc", lambda: self._export_notes_dialog(as_markdown=True),
            width=82, tooltip="Belgedeki tüm yapışkan not, metin kutusu ve vurguları Markdown olarak dışa aktar",
        )
        exp_col = ctk.CTkFrame(g_exp, height=10, fg_color="transparent")
        exp_col.pack(side="left", padx=(3, 0), pady=1)
        self._make_ribbon_mini_btn(
            exp_col, ".txt Çıktı", "export_doc", lambda: self._export_notes_dialog(as_markdown=False),
            width=92, tooltip="Notları düz metin (.txt) olarak dışa aktar",
        )
        self._make_ribbon_mini_btn(
            exp_col, "Not Paneli", "notes", self.toggle_right_panel,
            width=92, tooltip="Sağ çalışma & not defteri panelini aç/kapa (F8)",
        )

    def _build_ribbon_forms_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["forms"] = panel

        # Grup 1: Form Doldurma
        g_form = self._make_ribbon_group(panel, "Etkileşimli Formlar")
        btn_f = self._make_ribbon_big_btn(
            g_form, "Form\nDoldur", "form_mode", lambda: self.set_interaction_mode("form"),
            width=72, tooltip="PDF form kutularını (metin, onay kutusu, seçmeli liste) vurgula ve doldur",
        )
        self._form_tool_btns["form"] = btn_f

        # Grup 2: İmza, Damga & Görsel
        g_sign = self._make_ribbon_group(panel, "İmza, Damga & Görsel")
        btn_sig = self._make_ribbon_big_btn(
            g_sign, "İmzala", "signature", self.open_signature_dialog,
            width=66, tooltip="Şeffaf el yazısı imzası çiz, yükle ve belgeye yerleştir",
        )
        self._form_tool_btns["stamp_place"] = btn_sig
        self._make_ribbon_big_btn(
            g_sign, "Hazır\nDamga", "stamp", self.open_stamp_dialog,
            width=68, tooltip="ONAYLANDI, TASLAK, GİZLİ gibi tarihli resmî damga yerleştir",
        )
        self._make_ribbon_big_btn(
            g_sign, "Resim /\nLogo", "insert_image", self.insert_image_stamp_dialog,
            width=72, tooltip="Sayfaya PNG/JPG görsel veya logo ekle (sürükleyip boyutlandırabilirsiniz)",
        )

        # Grup 3: Snapshot, Tablo→Excel & Kalıcı Sansürleme
        g_sec = self._make_ribbon_group(panel, "Kırpma, Tablo & Sansür")
        btn_snap = self._make_ribbon_big_btn(
            g_sec, "Ekran\nKırp", "snapshot", lambda: self.set_interaction_mode("snapshot"),
            width=66, tooltip="Sayfadan alan seçip 300 DPI görüntü olarak panoya kopyala",
        )
        self._form_tool_btns["snapshot"] = btn_snap
        btn_tbl = self._make_ribbon_big_btn(
            g_sec, "Tablo\nExcel", "table_excel", self.start_table_crop_mode,
            width=66, tooltip="Ekran Kırp gibi sayfadan tablo alanı seçip Excel (.xlsx) veya CSV olarak çıkar",
        )
        self._form_tool_btns["table_crop"] = btn_tbl
        btn_red = self._make_ribbon_big_btn(
            g_sec, "Bölge\nSansürle", "redact", lambda: self.set_interaction_mode("redact"),
            width=72, tooltip="Seçilen alandaki metni, vektörü ve görseli kalıcı olarak yok et",
        )
        self._form_tool_btns["redact"] = btn_red

        # Grup 4: Sayfa Numarası, Sabitle & Temizle
        g_fin = self._make_ribbon_group(panel, "Sayfa No & Resmî İşlem", has_sep=False)
        self._make_ribbon_big_btn(
            g_fin, "Üst/Altbilgi\nSayfa No", "header_footer", self.open_header_footer_dialog,
            width=84, tooltip="Sayfalara üstbilgi, altbilgi ve dinamik sayfa numarası ekle (Ctrl+Z destekli)",
        )
        self._make_ribbon_big_btn(
            g_fin, "Sabitle\n(Flatten)", "flatten", self.flatten_current_document,
            width=78, tooltip="Doldurulan formları, imzaları ve notları kalıcı sayfa katmanına göm",
        )
        self._make_ribbon_big_btn(
            g_fin, "Gizli Veri\nTemizle", "clean_meta", self.scrub_current_metadata,
            width=78, tooltip="Belge yazarı, uygulama ve gizli XMP metadata bilgilerini temizle",
        )
        self._make_ribbon_big_btn(
            g_fin, "Şifrele /\nParola", "pdf_security", self.open_pdf_security_tool,
            width=74, tooltip="AES-256 ile PDF'e açılış veya izin parolası ekle ya da mevcut parolayı kaldır",
        )

    def _build_ribbon_draw_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["draw"] = panel

        g_pen = self._make_ribbon_group(panel, "Serbest Kalem")
        self._draw_pen_btn = self._make_ribbon_big_btn(
            g_pen, "Serbest\nKalem", "pen", lambda: self.set_interaction_mode("pen"),
            width=70, tooltip="Serbest kalem ile çizim yap",
        )
        nib_col1 = ctk.CTkFrame(g_pen, height=10, fg_color="transparent")
        nib_col1.pack(side="left", padx=(3, 1), pady=1)
        nib_col2 = ctk.CTkFrame(g_pen, height=10, fg_color="transparent")
        nib_col2.pack(side="left", padx=(1, 1), pady=1)
        for idx, (nk, n_lbl, n_tip) in enumerate(PEN_NIB_SPECS[:4]):
            target_col = nib_col1 if idx < 2 else nib_col2
            self._make_ribbon_mini_btn(
                target_col, n_lbl, f"nib_{nk}",
                lambda k=nk: (self.set_pen_nib(k), self.set_interaction_mode("pen")),
                width=84, tooltip=n_tip,
            )

        g_shapes = self._make_ribbon_group(panel, "Geometrik Şekiller & Ok Çeşitleri")
        for s_key, s_lbl, s_tip in SHAPE_TOOL_SPECS:
            lbl_2line = s_lbl.replace(" ", "\n", 1)
            sb = self._make_ribbon_big_btn(
                g_shapes, lbl_2line, f"shape_{s_key}", lambda k=s_key: self.set_shape_tool(k),
                width=74 if len(s_lbl) >= 9 else 66, tooltip=s_tip,
            )
            self.shape_tool_btns[s_key] = sb

        g_meas = self._make_ribbon_group(panel, "Ölçüm Araçları")
        for m_k, m_lbl, m_ico, m_tip in (
            ("distance", "Mesafe", "measure_dist", "İki nokta arasındaki çizgisel mesafeyi ölç (cm/mm/m)"),
            ("perimeter", "Çevre", "measure_perim", "Çoklu tıklayarak kenar çevre toplamını ölç"),
            ("area", "Alan", "measure_area", "Çokgen çizerek alan (cm²/m²) ve çevre ölç"),
        ):
            mb = self._make_ribbon_big_btn(
                g_meas, m_lbl, m_ico, lambda k=m_k: self.start_measure_tool(k),
                width=64, tooltip=m_tip,
            )
            self._measure_tool_btns[m_k] = mb

        g_edit = self._make_ribbon_group(panel, "Düzenle", has_sep=False)
        self.btn_draw_eraser = self._make_ribbon_big_btn(
            g_edit, "Silgi", "eraser", self.toggle_pen_eraser,
            width=62, tooltip="Çizim, şekil veya ok üzerine tıklayıp sil",
        )
        self._make_ribbon_big_btn(
            g_edit, "Geri Al", "undo", self.undo,
            width=64, tooltip="Son işlemi geri al (Ctrl+Z)",
        )
        self._make_ribbon_big_btn(
            g_edit, "Yinele", "redo", self.redo,
            width=64, tooltip="Geri alınan işlemi yinele (Ctrl+Y)",
        )
        self._draw_hw_btn = self._make_ribbon_big_btn(
            g_edit, "El Yazısı\n→ Metin", "handwriting_ocr", self.start_handwriting_crop_mode,
            width=74, tooltip="El yazısı çizim veya taranmış el yazısını seçip AI ile düz metne çevir (Ctrl+Shift+H)",
        )

    def _build_ribbon_view_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["view"] = panel

        g_layout = self._make_ribbon_group(panel, "Sayfa Düzeni")
        for m_key, m_lbl, m_tip in (
            ("single", "Tek\nSayfa", "Tek Sayfa Görünümü"),
            ("double", "Çift\nSayfa", "İkili Sayfa (Kitap Modu)"),
            ("continuous", "Sürekli\nKaydır", "Sürekli Kayan Sayfalar"),
        ):
            mb = self._make_ribbon_big_btn(
                g_layout, m_lbl, f"mode_{m_key}", lambda m=m_key: self.set_view_mode(m),
                width=70, tooltip=m_tip, active=(m_key == self.view_mode),
            )
            self._ribbon_mode_btns[m_key] = mb

        g_zoom = self._make_ribbon_group(panel, "Yakınlaştırma")
        self._make_ribbon_big_btn(
            g_zoom, "Sayfaya\nSığdır", "fit_page", self.set_fit_to_page,
            width=68, tooltip="Sayfayı ekrana sığdırıp ortala (Ctrl+0)",
        )
        self._make_ribbon_big_btn(
            g_zoom, "Genişliğe\nSığdır", "fit_width", self.set_fit_to_width,
            width=72, tooltip="Sayfayı pencere genişliğine sığdır",
        )
        zm_stack = ctk.CTkFrame(g_zoom, height=10, fg_color="transparent")
        zm_stack.pack(side="left", padx=(3, 1), pady=1)
        self._make_ribbon_mini_btn(zm_stack, "Yakınlaş (+)", "zoom_in", self.zoom_in, width=102, tooltip="Yakınlaştır (Ctrl+Artı)")
        self._make_ribbon_mini_btn(zm_stack, "Uzaklaş (−)", "zoom_out", self.zoom_out, width=102, tooltip="Uzaklaştır (Ctrl+Eksi)")

        btn_100 = ctk.CTkButton(
            g_zoom,
            text="%100",
            command=lambda: self._zoom_to(1.0),
            width=58,
            height=68,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
        )
        btn_100.pack(side="left", fill="y", padx=2, pady=1)
        self._style_action_btn(btn_100, False, inactive_fg="transparent")
        ModernTooltip(btn_100, "Gerçek boyut (%100)")

        g_disp = self._make_ribbon_group(panel, "Ekran & Tema")
        self._make_ribbon_big_btn(
            g_disp, "90°\nDöndür", "rotate", self.rotate_current_view,
            width=58, tooltip="Aktif sayfayı 90° sağa döndür",
        )
        self.btn_theme_cream = self._make_ribbon_big_btn(
            g_disp, "Normal\nTema", "theme_cream", lambda: self.set_app_theme("cream"),
            width=58, tooltip="Varsayılan Klasik Krem arayüze ve Normal okuma moduna geri dön",
            active=(getattr(self, "app_ui_theme", "cream") == "cream"),
        )
        self.btn_theme_white = self._make_ribbon_big_btn(
            g_disp, "Tam\nBeyaz", "theme_white", lambda: self.toggle_app_theme("white"),
            width=56, tooltip="Tam Beyaz temayı aç/kapa (tekrar tıklayınca Normal temaya döner)",
            active=(getattr(self, "app_ui_theme", "cream") == "white"),
        )
        self.btn_theme_dark = self._make_ribbon_big_btn(
            g_disp, "Tam\nKoyu", "theme_dark", lambda: self.toggle_app_theme("dark"),
            width=56, tooltip="Tam Koyu temayı aç/kapa (tekrar tıklayınca Normal temaya döner)",
            active=(getattr(self, "app_ui_theme", "cream") == "dark"),
        )
        self.btn_reading_theme = self._make_ribbon_big_btn(
            g_disp, f"Tema:\n{READING_THEMES['normal']['label']}", "theme_mode", self.cycle_reading_theme,
            width=62, tooltip="Sayfa Okuma Filtresi: Normal → Sepya → Koyu (Ctrl+D)",
        )
        self._make_ribbon_big_btn(
            g_disp, "Sesli\nOku", "tts_read", self.open_read_aloud_bar,
            width=56, tooltip="Akıcı Türkçe / İngilizce sesli okuma çubuğunu aç",
        )
        self._make_ribbon_big_btn(
            g_disp, "Tam\nEkran", "fullscreen", self.toggle_fullscreen,
            width=56, tooltip="Tam Ekran Modu (F11)",
        )
        pan_col = ctk.CTkFrame(g_disp, height=10, fg_color="transparent")
        pan_col.pack(side="left", padx=(3, 0), pady=1)
        self._make_ribbon_mini_btn(pan_col, "Sol Gezinme", "nav", self.toggle_left_sidebar, width=104, tooltip="Sol paneli aç/kapa (F4)")
        self._make_ribbon_mini_btn(pan_col, "Sağ Çalışma", "notes", self.toggle_right_panel, width=104, tooltip="Sağ paneli aç/kapa (F8)")

        g_upd = self._make_ribbon_group(panel, "Uygulama", has_sep=False)
        self.btn_ribbon_pin_view = self._make_ribbon_big_btn(
            g_upd,
            "Şeridi\nSabitle" if getattr(self, "_ribbon_pinned", True) else "Kayan\nŞerit",
            "pin_on" if getattr(self, "_ribbon_pinned", True) else "pin_off",
            self.toggle_ribbon_pinned,
            width=70,
            tooltip="Üst şeridi sabitle veya fare çekilince kapanan kayan panele çevir (Ctrl+F1)",
            active=not getattr(self, "_ribbon_pinned", True),
        )
        self.btn_view_compact_mode = self._make_ribbon_big_btn(
            g_upd,
            "Sade\nGörünüm",
            "layout_compact",
            lambda: self.set_toolbar_mode("compact" if getattr(self, "_ui_toolbar_mode", "standard") != "compact" else "standard"),
            width=74,
            tooltip="İlk sürümlerdeki tek satırlı sade araç çubuğu ile Standart Şerit arasında geç",
            active=getattr(self, "_ui_toolbar_mode", "standard") == "compact",
        )
        self._make_ribbon_big_btn(
            g_upd, "İki PDF\nKarşılaştır", "pdf_compare", self.open_pdf_compare_dialog,
            width=76, tooltip="İki PDF sürümünü yan yana senkronize görsel ve metin farklarıyla karşılaştır (Ctrl+Shift+D)",
        )
        self._make_ribbon_big_btn(
            g_upd, "Güncellemeleri\nDenetle", "update", self.open_update_dialog,
            width=98, tooltip="Yeni bir sürüm olup olmadığını uzaktan kontrol et ve tek tıkla indir",
        )

    def _build_ribbon_ai_tab(self):
        panel = ctk.CTkFrame(self._ribbon_inner, height=10, fg_color="transparent")
        self._ribbon_panels["ai"] = panel

        g_chat = self._make_ribbon_group(panel, "Belge Asistanı")
        self._make_ribbon_big_btn(
            g_chat, "PDF ile\nSohbet", "ai_chat", self.open_ai_chat_panel,
            width=76, tooltip="Sağ panelde kaynak atıflı ([S.N]) AI Sohbet asistanını aç (tek veya çoklu sekme)",
        )
        self._make_ribbon_big_btn(
            g_chat, "Belge\nÖzeti", "ai_summary", lambda: self.open_ai_summary_dialog(initial_scope="all", auto_start=False),
            width=72, tooltip="Tüm belgenin Yönetici / Maddeli / Çalışma / Tarih-Sayı özetini çıkar (map-reduce destekli)",
        )
        self._make_ribbon_big_btn(
            g_chat, "Sayfa /\nBölüm Özeti", "ai_section", lambda: self.open_ai_summary_dialog(initial_scope="page", auto_start=False),
            width=84, tooltip="Aktif sayfayı, özel sayfa aralığını veya İçindekiler bölümünü AI ile özetle",
        )

        g_sel = self._make_ribbon_group(panel, "Seçili Metin İşlemleri")
        self._make_ribbon_big_btn(
            g_sel, "Basitleştir\n(Sade)", "ai_simplify", lambda: self.handle_selection_ai_action("simplify"),
            width=78, tooltip="Seçili cümleyi herkesin anlayacağı sade Türkçeye dönüştür",
        )
        self._make_ribbon_big_btn(
            g_sel, "Akademik\nAçıkla", "ai_section", lambda: self.handle_selection_ai_action("explain"),
            width=74, tooltip="Seçili teknik kavramı mantığı ve somut örneğiyle açıkla",
        )
        sel_col = ctk.CTkFrame(g_sel, height=10, fg_color="transparent")
        sel_col.pack(side="left", padx=(2, 0), pady=1)
        self._make_ribbon_mini_btn(
            sel_col, "Madde Madde Çıkar", "ai_bullets", lambda: self.handle_selection_ai_action("bullets"),
            width=142, tooltip="Seçili metni kısa ve düzenli maddelere böl",
        )
        self._make_ribbon_mini_btn(
            sel_col, "Terim Çıkar (Sözlük)", "ai_terms", lambda: self.handle_selection_ai_action("terms"),
            width=142, tooltip="Seçili metinden teknik terimleri çıkarıp tek tıkla Belge Sözlüğü'ne ekle",
        )

        g_tr = self._make_ribbon_group(panel, "Çeviri, OCR & Fark Analizi")
        self._make_ribbon_big_btn(
            g_tr, "AI\nÇevir", "translate", self.translate_current_selection,
            width=66, tooltip="Seçili metni bağlamsal AI ile çevir (Ctrl+T)",
        )
        self._make_ribbon_big_btn(
            g_tr, "El Yazısı\nOCR", "handwriting_ocr", self.start_handwriting_crop_mode,
            width=74, tooltip="El yazısı notları AI ile seçip düz metne çevir (Ctrl+Shift+H)",
        )
        self._make_ribbon_big_btn(
            g_tr, "Karşılaştır\nAI Yorum", "pdf_compare", self.open_pdf_compare_dialog,
            width=80, tooltip="İki PDF'i karşılaştırıp '✨ AI Yorumla' ile değişiklik özeti ve risk analizi al (Ctrl+Shift+D)",
        )

        g_cfg = self._make_ribbon_group(panel, "Sağlayıcı & Gizlilik", has_sep=False)
        btn_ai_cfg = self._make_ribbon_big_btn(
            g_cfg, "AI\nAyarları", "translate", self.open_translation_settings,
            width=76, tooltip="Gemini, OpenAI, Claude, Groq/DeepSeek veya çevrimdışı Ollama ayarlarını yönet (DPAPI korumalı)",
        )
        self._translate_cfg_btns.append(btn_ai_cfg)
        self._sync_translate_cfg_btn_styles()

    def _sync_translate_cfg_btn_styles(self):
        ready = self.translation_config.is_ready()
        is_dark = getattr(self, "app_ui_theme", "cream") == "dark"
        for btn in getattr(self, "_translate_cfg_btns", ()):
            try:
                if not btn.winfo_exists():
                    continue
                if ready:
                    btn.configure(
                        fg_color="#1E293B" if is_dark else "#EEF2FF",
                        hover_color="#334155" if is_dark else "#E0E7FF",
                        border_width=1,
                        border_color="#6366F1" if is_dark else "#C7D2FE",
                        text_color=COLORS["text_main"],
                    )
                else:
                    self._style_action_btn(btn, False, inactive_fg="transparent")
            except Exception:
                pass

    def _on_ribbon_header_configure(self, _event=None):
        if getattr(self, "_app_closing", False):
            return
        if self._ribbon_layout_job is not None:
            try:
                self.after_cancel(self._ribbon_layout_job)
            except Exception:
                pass
        self._ribbon_layout_job = self.after(35, self._sync_responsive_ribbon_header)

    def _sync_responsive_ribbon_header(self):
        self._ribbon_layout_job = None
        if getattr(self, "_app_closing", False) or not self.winfo_exists() or not hasattr(self, "ribbon_tabs_bar"):
            return
        self.close_file_menu()
        bar_w = int(self.ribbon_tabs_bar.winfo_width() or 0)
        if bar_w <= 10:
            bar_w = int(self.winfo_width() or 1280)
        try:
            scale = max(1.0, float(self.ribbon_tabs_bar._get_widget_scaling()))
        except Exception:
            scale = 1.0

        toolbar_mode = getattr(self, "_ui_toolbar_mode", "standard")
        if self._tab_order and abs(bar_w - getattr(self, "_last_tabbar_render_w", 0)) >= 60:
            self._last_tabbar_render_w = bar_w
            self._render_tab_bar()

        wide_thresh = int((1220 if toolbar_mode == "compact" else 1360) * scale)
        compact_thresh = int(840 * scale)

        if bar_w >= wide_thresh:
            target_mode = "wide"
        elif bar_w >= compact_thresh:
            target_mode = "stacked"
        else:
            target_mode = "compact"

        layout_sig = f"{toolbar_mode}:{target_mode}"
        if layout_sig == self._ribbon_header_layout_mode:
            if getattr(self, "_ribbon_flyout_open", False):
                self._position_ribbon_flyout()
            return
        self._ribbon_header_layout_mode = layout_sig

        is_compact = target_mode == "compact"
        spec_map = self._ribbon_tab_compact_specs if is_compact else self._ribbon_tab_full_specs
        for key, btn in self.ribbon_tab_btns.items():
            lbl, w_px = spec_map.get(key, ("", 92))
            if lbl:
                btn.configure(text=lbl, width=w_px)
                wrap, _ = self._ribbon_tab_wrappers[key]
                wrap.configure(width=w_px)

        self.btn_toggle_left.configure(
            text="" if is_compact else "Gezinme",
            width=36 if is_compact else 96,
        )
        self.btn_find.configure(
            text="" if is_compact else "Bul...",
            width=36 if is_compact else 86,
            anchor="center" if is_compact else "w",
        )
        if not getattr(self, "_has_pending_remote_update", False):
            self.btn_check_updates.configure(
                text="" if is_compact else "Güncelle",
                width=36 if is_compact else 96,
            )
        self.btn_toggle_right.configure(
            text="" if is_compact else "Çalışma",
            width=36 if is_compact else 92,
        )

        self._tabs_host.pack_forget()
        self._compact_tools_host.pack_forget()
        if toolbar_mode == "compact":
            if target_mode == "wide":
                if self._dedicated_tabs_row.winfo_manager():
                    self._dedicated_tabs_row.pack_forget()
                if not self._qa_sep.winfo_manager():
                    self._qa_sep.pack(side="left", padx=(4, 6), pady=9)
                self._compact_tools_host.pack(in_=self._top_qa_row, side="left", fill="y", pady=4)
            else:
                if self._qa_sep.winfo_manager():
                    self._qa_sep.pack_forget()
                if not self._dedicated_tabs_row.winfo_manager():
                    self._dedicated_tabs_row.pack(side="bottom", fill="x")
                self._compact_tools_host.pack(in_=self._dedicated_tabs_row, side="left", fill="y", padx=(8, 4), pady=2)
            self._compact_tools_host.lift()
        else:
            if target_mode == "wide":
                if self._dedicated_tabs_row.winfo_manager():
                    self._dedicated_tabs_row.pack_forget()
                if not self._qa_sep.winfo_manager():
                    self._qa_sep.pack(side="left", padx=(4, 6), pady=9)
                self._tabs_host.pack(in_=self._top_qa_row, side="left", fill="y", pady=(6, 0))
            else:
                if self._qa_sep.winfo_manager():
                    self._qa_sep.pack_forget()
                if not self._dedicated_tabs_row.winfo_manager():
                    self._dedicated_tabs_row.pack(side="bottom", fill="x")
                self._tabs_host.pack(in_=self._dedicated_tabs_row, side="left", fill="y", padx=(8, 4), pady=(3, 0))
            self._tabs_host.lift()
            if getattr(self, "_ribbon_flyout_open", False):
                self.after_idle(self._position_ribbon_flyout)

    def _on_ribbon_canvas_configure(self, event=None):
        if not hasattr(self, "_ribbon_canvas") or not self.winfo_exists():
            return
        if event is not None and event.height > 20:
            self._ribbon_canvas.itemconfigure(self._ribbon_canvas_win, height=event.height - 1)
        self._update_ribbon_scroll_controls()

    def _scroll_ribbon_horizontal(self, delta_px: int):
        if not hasattr(self, "_ribbon_canvas"):
            return
        cv_w = max(1, self._ribbon_canvas.winfo_width())
        inner_w = max(1, self._ribbon_inner.winfo_reqwidth())
        if inner_w <= cv_w:
            return
        cur_left = self._ribbon_canvas.xview()[0] * inner_w
        new_frac = max(0.0, min(1.0, (cur_left + delta_px) / inner_w))
        self._ribbon_canvas.xview_moveto(new_frac)

    def _update_ribbon_scroll_controls(self):
        if not hasattr(self, "_ribbon_canvas") or not self.winfo_exists():
            return
        inner_w = max(1, self._ribbon_inner.winfo_reqwidth())
        cv_h = max(96, self._ribbon_canvas.winfo_height() - 1)
        self._ribbon_canvas.itemconfigure(self._ribbon_canvas_win, height=cv_h)
        self._ribbon_canvas.configure(scrollregion=(0, 0, inner_w, cv_h))
        toolbar_w = max(1, self.toolbar.winfo_width())
        need_scroll = toolbar_w > 40 and inner_w > (toolbar_w - 6)
        if need_scroll:
            if not self._btn_rib_scroll_l.winfo_manager():
                self._btn_rib_scroll_l.pack(side="left", before=self._ribbon_canvas, padx=(2, 1), pady=4)
                self._btn_rib_scroll_r.pack(side="right", before=self._ribbon_canvas, padx=(1, 2), pady=4)
        else:
            if self._btn_rib_scroll_l.winfo_manager():
                self._btn_rib_scroll_l.pack_forget()
                self._btn_rib_scroll_r.pack_forget()
            self._ribbon_canvas.xview_moveto(0.0)

    def _build_compact_toolbar_contents(self):
        """İlk sürümlerdeki tek satırlı sade araç çubuğu düğmelerini kurar."""
        parent = self._compact_tools_host
        self._compact_mode_btns = {}
        self._compact_action_btns = []
        self._compact_seps = []

        def _c_sep():
            sp = tk.Frame(parent, width=1, height=22, bg=COLORS["ribbon_sep"], bd=0, highlightthickness=0)
            sp.pack(side="left", padx=4, pady=6)
            self._compact_seps.append(sp)

        def _c_btn(icon_key: str, cmd, tip: str, text: str = "", width: int = 30, mode_key: str | None = None):
            btn = ctk.CTkButton(
                parent,
                text=text,
                image=self.icons[icon_key],
                compound="left",
                width=width,
                height=30,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                command=cmd,
            )
            btn.pack(side="left", padx=1, pady=1)
            self._style_action_btn(btn, mode_key == self.interaction_mode if mode_key else False, inactive_fg="transparent")
            if tip:
                ModernTooltip(btn, tip)
            self._compact_action_btns.append(btn)
            if mode_key:
                self._compact_mode_btns[mode_key] = btn
            return btn

        _c_btn("save", self.save_pdf_inplace, "Kaydet (Ctrl+S)")
        _c_btn("save_as", self.save_pdf_as, "Farklı Kaydet (Ctrl+Shift+S)")
        _c_btn("print", self.open_print_dialog, "Yazdır (Ctrl+P)", width=28)
        _c_sep()
        _c_btn("cursor", lambda: self.set_interaction_mode("select"), "Metin Seçim Modu", text="Seç", width=50, mode_key="select")
        _c_btn("textbox", lambda: self.set_interaction_mode("freetext"), "Metin Kutusu Ekle", mode_key="freetext")
        _c_btn("sticky", lambda: self.set_interaction_mode("sticky"), "Yapışkan Not Ekle", mode_key="sticky")
        _c_btn("markup_highlight", lambda: self._apply_selection_markup("highlight"), "Seçili Metni Fosforla Vurgula")
        _c_btn("pen", lambda: self.set_interaction_mode("pen"), "Serbest Kalem", mode_key="pen")
        self.btn_compact_eraser = _c_btn("eraser", self.toggle_pen_eraser, "Silgi (Çizim / Şekil Sil)")
        _c_btn("undo", self.undo, "Geri Al (Ctrl+Z)")
        _c_btn("redo", self.redo, "Yinele (Ctrl+Y)")
        _c_sep()
        _c_btn("fit_page", self.set_fit_to_page, "Sayfaya Sığdır (Ctrl+0)")
        _c_btn("zoom_out", self.zoom_out, "Uzaklaş (Ctrl+Eksi)", width=28)
        _c_btn("zoom_in", self.zoom_in, "Yakınlaş (Ctrl+Artı)", width=28)
        _c_btn("rotate", self.rotate_current_view, "90° Sağa Döndür")
        _c_sep()
        _c_btn("tts_read", self.open_read_aloud_bar, "Sesli Oku")
        _c_btn("translate", self.translate_current_selection, "AI Çevir (Ctrl+T)", text="Çevir", width=56)
        _c_sep()
        self.btn_switch_standard_mode = _c_btn(
            "layout_ribbon",
            lambda: self.set_toolbar_mode("standard"),
            "Sekmeli Standart Şerit Görünümüne Geç",
            text="Şerit",
            width=58,
        )

    def _sync_pin_and_mode_buttons(self):
        pinned = getattr(self, "_ribbon_pinned", True)
        is_compact = getattr(self, "_ui_toolbar_mode", "standard") == "compact"
        if hasattr(self, "btn_ribbon_pin") and self.btn_ribbon_pin.winfo_exists():
            self.btn_ribbon_pin.configure(
                image=self.icons["pin_on"] if pinned else self.icons["pin_off"],
                fg_color="transparent" if pinned else COLORS["peach_bg"],
                hover_color=COLORS["tab_hover"] if pinned else COLORS["peach_hover"],
                border_width=0 if pinned else 1,
                border_color=COLORS["peach_border"],
            )
        if hasattr(self, "btn_ribbon_pin_view") and self.btn_ribbon_pin_view.winfo_exists():
            self.btn_ribbon_pin_view.configure(
                text="Şeridi\nSabitle" if pinned else "Kayan\nŞerit",
                image=self.icons.get("lg_pin_on" if pinned else "lg_pin_off", self.icons["pin_on" if pinned else "pin_off"]),
            )
            self._style_action_btn(self.btn_ribbon_pin_view, not pinned, inactive_fg="transparent")
        if hasattr(self, "btn_view_compact_mode") and self.btn_view_compact_mode.winfo_exists():
            self._style_action_btn(self.btn_view_compact_mode, is_compact, inactive_fg="transparent")
        if hasattr(self, "_btn_file_toolbar_mode") and self._btn_file_toolbar_mode.winfo_exists():
            self._btn_file_toolbar_mode.configure(
                text="Standart Şerit Görünümü" if is_compact else "Sade Tek Satır Görünüm",
                image=self.icons["layout_ribbon" if is_compact else "layout_compact"],
            )
        for mk, btn in getattr(self, "_compact_mode_btns", {}).items():
            if btn.winfo_exists():
                self._style_action_btn(btn, mk == getattr(self, "interaction_mode", "select"), inactive_fg="transparent")

    def toggle_ribbon_pinned(self, save_pref: bool = True):
        if getattr(self, "_ui_toolbar_mode", "standard") == "compact":
            self.set_toolbar_mode("standard", save_pref=False)
        self._ribbon_pinned = not getattr(self, "_ribbon_pinned", True)
        self._cancel_hide_ribbon_flyout()
        self._ribbon_flyout_open = False
        self._apply_toolbar_layout_mode()
        if save_pref and hasattr(self, "_schedule_session_save"):
            self._schedule_session_save()
        if hasattr(self, "status_label"):
            self.status_label.configure(
                text="Üst şerit sabitlendi." if self._ribbon_pinned
                else "Kayan şerit modu: Sekme başlıklarına gelince açılır, fareyi çekince gizlenir."
            )

    def set_toolbar_mode(self, mode: str, *, save_pref: bool = True):
        target = "compact" if mode == "compact" else "standard"
        self._ui_toolbar_mode = target
        self._cancel_hide_ribbon_flyout()
        self._ribbon_flyout_open = False
        self._ribbon_header_layout_mode = ""
        self._apply_toolbar_layout_mode()
        if save_pref and hasattr(self, "_schedule_session_save"):
            self._schedule_session_save()
        if hasattr(self, "status_label"):
            self.status_label.configure(
                text="Görünüm modu: Sade (İlk sürümlerdeki tek satır araç çubuğu)." if target == "compact"
                else "Görünüm modu: Standart (Sekmeli şerit)."
            )

    def _apply_toolbar_layout_mode(self):
        self._sync_pin_and_mode_buttons()
        self._sync_responsive_ribbon_header()
        if hasattr(self, "paned_window"):
            self._sync_top_bars_visibility()

    def _cancel_hide_ribbon_flyout(self):
        job = getattr(self, "_ribbon_hide_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            self._ribbon_hide_job = None

    def _position_ribbon_flyout(self):
        if not self.winfo_exists() or not hasattr(self, "toolbar") or not hasattr(self, "ribbon_tabs_bar"):
            return
        try:
            scale = max(1.0, float(self._get_widget_scaling()))
        except Exception:
            scale = 1.0
        y_px = (self.ribbon_tabs_bar.winfo_y() + self.ribbon_tabs_bar.winfo_height()) / scale
        self.toolbar.place(x=0, y=max(36, int(round(y_px))), relwidth=1.0)
        self.toolbar.lift()
        self.after_idle(self._update_ribbon_scroll_controls)

    def _show_ribbon_flyout(self):
        if self.is_fullscreen or getattr(self, "_ui_toolbar_mode", "standard") != "standard" or getattr(self, "_ribbon_pinned", True):
            return
        self._cancel_hide_ribbon_flyout()
        if self.toolbar.winfo_manager() == "pack":
            self.toolbar.pack_forget()
        self._ribbon_flyout_open = True
        self._position_ribbon_flyout()

    def _hide_ribbon_flyout(self):
        self._cancel_hide_ribbon_flyout()
        if not getattr(self, "_ribbon_flyout_open", False):
            return
        self._ribbon_flyout_open = False
        if not getattr(self, "_ribbon_pinned", True) and hasattr(self, "toolbar"):
            try:
                self.toolbar.place_forget()
            except Exception:
                pass

    def _on_ribbon_tab_hover(self, _tab_key: str):
        if getattr(self, "_ui_toolbar_mode", "standard") != "standard" or getattr(self, "_ribbon_pinned", True) or self.is_fullscreen:
            return
        self._show_ribbon_flyout()

    def _schedule_hide_ribbon_flyout(self):
        if getattr(self, "_ribbon_pinned", True) or not getattr(self, "_ribbon_flyout_open", False):
            return
        self._cancel_hide_ribbon_flyout()
        try:
            self._ribbon_hide_job = self.after(320, self._maybe_hide_ribbon_flyout)
        except Exception:
            self._ribbon_hide_job = None

    def _maybe_hide_ribbon_flyout(self):
        self._ribbon_hide_job = None
        if not self.winfo_exists() or getattr(self, "_ribbon_pinned", True) or not getattr(self, "_ribbon_flyout_open", False):
            return
        try:
            px, py = self.winfo_pointerxy()
            for box_w in (self.toolbar, self._tabs_host):
                if box_w is None or not box_w.winfo_ismapped():
                    continue
                x0 = box_w.winfo_rootx()
                y0 = box_w.winfo_rooty()
                x1 = x0 + box_w.winfo_width()
                y1 = y0 + box_w.winfo_height()
                if x0 <= px <= x1 and y0 <= py <= y1:
                    return
        except Exception:
            pass
        self._hide_ribbon_flyout()

    def select_ribbon_tab(self, tab_key: str, *, show_flyout: bool = True):
        if tab_key not in self._ribbon_panels:
            return
        self.close_file_menu()
        if getattr(self, "_ui_toolbar_mode", "standard") == "compact" and show_flyout:
            self.set_toolbar_mode("standard", save_pref=False)
        self._active_ribbon_tab = tab_key
        for k, panel in self._ribbon_panels.items():
            if k == tab_key:
                panel.pack(fill="both", expand=True, padx=6, pady=(2, 1))
            elif panel.winfo_manager():
                panel.pack_forget()
        for k, btn in self.ribbon_tab_btns.items():
            wrap, accent = self._ribbon_tab_wrappers[k]
            if k == tab_key:
                wrap.configure(fg_color=COLORS["ribbon_tab_active_bg"])
                accent.configure(fg_color=COLORS["ribbon_accent"])
                btn.configure(
                    fg_color=COLORS["ribbon_tab_active_bg"],
                    hover_color=COLORS["ribbon_tab_active_bg"],
                    text_color=COLORS["ribbon_tab_active_text"],
                )
            else:
                wrap.configure(fg_color="transparent")
                accent.configure(fg_color="transparent")
                btn.configure(
                    fg_color="transparent",
                    hover_color=COLORS["ribbon_tab_hover"],
                    text_color=COLORS["ribbon_tab_inactive_text"],
                )
        if hasattr(self, "_ribbon_canvas"):
            self._ribbon_canvas.xview_moveto(0.0)
            self.after_idle(self._update_ribbon_scroll_controls)
        if show_flyout and not getattr(self, "_ribbon_pinned", True) and self.winfo_ismapped():
            self._show_ribbon_flyout()

    def open_update_dialog(self):
        """Uzaktan güncelleme denetleme ve uygulama penceresini açar."""
        if hasattr(self, "_open_remote_updater_window"):
            self._open_remote_updater_window()

    def _open_draw_tab_shape(self):
        self.select_ribbon_tab("draw")
        self.set_shape_tool(self.shape_kind)

    def _build_tab_bar(self):
        """Sol üstte açık PDF sekmelerini yan yana gösteren sekme çubuğunu oluşturur."""
        self.tab_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["tab_bg"],
            border_width=1,
            border_color=COLORS["border"],
            height=40,
        )
        self.tabs_scroll_inner = ctk.CTkFrame(self.tab_bar, fg_color="transparent")
        self.tabs_scroll_inner.pack(side="left", fill="x", expand=True, padx=(8, 4), pady=4)

    def _render_tab_bar(self):
        for w in self.tabs_scroll_inner.winfo_children():
            w.destroy()
        n_tabs = max(1, len(self._tab_order))
        try:
            scale = max(1.0, float(self.tab_bar._get_widget_scaling()))
            bar_w = int(self.tab_bar.winfo_width() or 0)
            if bar_w <= 20:
                bar_w = int(self.winfo_width() or 1280)
            avail_px = max(620, int(bar_w / scale))
        except Exception:
            avail_px = 1280
        self._last_tabbar_render_w = avail_px
        per_tab_px = max(150, (avail_px - 76) // n_tabs)
        max_chars = max(18, min(68, int((per_tab_px - 44) / 7.2)))

        for tid in self._tab_order:
            t_info = self._tabs.get(tid)
            if not t_info:
                continue
            is_act = tid == self._active_tab_id
            unsaved = self.has_unsaved_annots if is_act else bool(t_info.get("has_unsaved_annots"))
            name = os.path.basename(t_info.get("doc_path") or "Belge.pdf")
            short_n = name if len(name) <= max_chars else name[: max_chars - 3] + "..."
            label_txt = f"• {short_n}" if unsaved else short_n

            pill = ctk.CTkFrame(
                self.tabs_scroll_inner,
                corner_radius=8,
                fg_color=COLORS["bg_surface"] if is_act else COLORS["sand_bg"],
                border_width=1.5 if is_act else 1,
                border_color=COLORS["peach_accent"] if is_act else COLORS["sand_border"],
                height=30,
            )
            pill.pack(side="left", padx=(0, 5))

            btn_tab = ctk.CTkButton(
                pill,
                text=label_txt,
                width=28,
                height=26,
                corner_radius=6,
                fg_color="transparent",
                hover_color=COLORS["list_selected"] if is_act else COLORS["sand_hover"],
                text_color=COLORS["text_main"] if is_act else COLORS["text_muted"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold" if is_act else "normal"),
                command=lambda target_id=tid: self.switch_tab(target_id),
            )
            btn_tab.pack(side="left", padx=(6, 2), pady=1)
            ModernTooltip(btn_tab, t_info.get("doc_path") or name)

            btn_x = ctk.CTkButton(
                pill,
                text="✕",
                width=22,
                height=22,
                corner_radius=5,
                fg_color="transparent",
                hover_color=COLORS["rose_bg"],
                text_color=COLORS["text_muted"],
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda target_id=tid: self.close_tab(target_id),
            )
            btn_x.pack(side="right", padx=(0, 4), pady=1)

        if self._tab_order:
            btn_new_tab = ctk.CTkButton(
                self.tabs_scroll_inner,
                text="+",
                width=28,
                height=26,
                corner_radius=7,
                fg_color=COLORS["sand_bg"],
                hover_color=COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["sand_border"],
                text_color=COLORS["sand_text"],
                font=ctk.CTkFont(size=13, weight="bold"),
                command=self.open_pdf_dialog,
            )
            btn_new_tab.pack(side="left", padx=(2, 0))
            ModernTooltip(btn_new_tab, "Yeni sekmede başka bir PDF aç (Ctrl+O)")

    # ======================== 2. BAĞLAMSAL YAPIŞKAN NOT ÇUBUĞU ========================
    def _build_sticky_bar(self):
        self.sticky_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
            height=34,
        )
        grp = ctk.CTkFrame(self.sticky_bar, fg_color="transparent")
        grp.pack(side="left", padx=12, pady=4)

        ctk.CTkLabel(
            grp,
            text="Yapışkan Not Rengi:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.sticky_color_btns: dict[str, ctk.CTkButton] = {}
        for key, info in STICKY_THEMES.items():
            b = ctk.CTkButton(
                grp,
                text="",
                width=20,
                height=20,
                corner_radius=10,
                fg_color=info["hex"],
                hover_color=info["border"],
                border_width=2 if key == self.sticky_color_key else 0,
                border_color=COLORS["text_main"],
                command=lambda k=key: self.set_sticky_color(k),
            )
            b.pack(side="left", padx=3)
            ModernTooltip(b, f"Yapışkan Not Rengi: {info['name']}")
            self.sticky_color_btns[key] = b

        ctk.CTkLabel(
            grp,
            text="  •  Sayfada not eklemek istediğiniz konuma tıklayın (Çıkmak için ESC)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(8, 0))

    def _build_pen_bar(self):
        self.pen_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )

        row_top = ctk.CTkFrame(self.pen_bar, fg_color="transparent")
        row_top.pack(fill="x", padx=12, pady=(4, 2))

        ctk.CTkLabel(
            row_top,
            text="Uç Tipi:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.pen_nib_var = ctk.StringVar(value=PEN_NIB_SPECS[0][2])
        self.pen_nib_btns: dict[str, ctk.CTkButton] = {}
        for nib_key, short_lbl, tip_txt in PEN_NIB_SPECS:
            is_active = nib_key == self.pen_nib
            nb = ctk.CTkButton(
                row_top,
                text=short_lbl,
                image=self.icons[f"nib_{nib_key}"],
                compound="left",
                command=lambda k=nib_key: self.set_pen_nib(k),
                width=84,
                height=26,
                corner_radius=8,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color=COLORS["peach_bg"] if is_active else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_active else COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["peach_border"] if is_active else COLORS["sand_border"],
                text_color=COLORS["peach_text"] if is_active else COLORS["sand_text"],
            )
            nb.pack(side="left", padx=2)
            ModernTooltip(nb, tip_txt)
            self.pen_nib_btns[nib_key] = nb

        self.btn_pen_undo = ctk.CTkButton(
            row_top,
            text="↩ Geri Al",
            command=self.undo_last_ink,
            width=82,
            height=26,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_pen_undo.pack(side="right", padx=(6, 0))
        ModernTooltip(self.btn_pen_undo, "Son kalem çizimini veya vurgulamayı geri al (Ctrl+Z)")

        self.btn_pen_eraser = ctk.CTkButton(
            row_top,
            text="Silgi",
            image=self.icons["eraser"],
            compound="left",
            command=self.toggle_pen_eraser,
            width=74,
            height=26,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_pen_eraser.pack(side="right", padx=2)
        ModernTooltip(self.btn_pen_eraser, "Çizilen kalem izlerine tıklayarak veya sürükleyerek silin")

        row_btm = ctk.CTkFrame(self.pen_bar, fg_color="transparent")
        row_btm.pack(fill="x", padx=12, pady=(2, 5))

        ctk.CTkLabel(
            row_btm,
            text="Kalınlık:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.pen_thick_btns: dict[int, ctk.CTkButton] = {}
        for thick_val, tip_txt in PEN_THICKNESS_PRESETS:
            is_act = int(self.pen_width) == thick_val
            tb = ctk.CTkButton(
                row_btm,
                text="",
                image=self.icons[f"thick_{thick_val}"],
                command=lambda v=thick_val: self.set_pen_width(v),
                width=28,
                height=24,
                corner_radius=7,
                fg_color=COLORS["peach_bg"] if is_act else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_act else COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["peach_border"] if is_act else COLORS["sand_border"],
            )
            tb.pack(side="left", padx=2)
            ModernTooltip(tb, tip_txt)
            self.pen_thick_btns[thick_val] = tb

        self.pen_width_slider = ctk.CTkSlider(
            row_btm,
            from_=1,
            to=20,
            number_of_steps=19,
            width=92,
            button_color=COLORS["peach_accent"],
            progress_color=COLORS["peach_border"],
            command=self._on_pen_width_change,
        )
        self.pen_width_slider.pack(side="left", padx=(6, 4))
        self.pen_width_slider.set(self.pen_width)

        self.lbl_pen_width = ctk.CTkLabel(
            row_btm,
            text=f"{int(self.pen_width)} pt",
            width=36,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_pen_width.pack(side="left", padx=(2, 6))

        self.pen_preview_canvas = tk.Canvas(
            row_btm,
            width=28,
            height=24,
            bg=COLORS["bg_surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        self.pen_preview_canvas.pack(side="left", padx=(0, 14))
        ModernTooltip(self.pen_preview_canvas, "Aktif kalem ucu ve kalınlık önizlemesi")

        ctk.CTkLabel(
            row_btm,
            text="Renk:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 4))

        self.pen_color_btns: dict[str, ctk.CTkButton] = {}
        for hx, cname in PEN_COLORS:
            cb = ctk.CTkButton(
                row_btm,
                text="",
                width=18,
                height=18,
                corner_radius=9,
                fg_color=hx,
                hover_color=hx,
                border_width=2 if hx == self.pen_color else 0,
                border_color=COLORS["text_main"],
                command=lambda c=hx: self.set_pen_color(c),
            )
            cb.pack(side="left", padx=2)
            ModernTooltip(cb, f"Kalem Rengi: {cname}")
            self.pen_color_btns[hx] = cb

        self.btn_pen_custom_color = ctk.CTkButton(
            row_btm,
            text="🎨",
            width=28,
            height=24,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(size=12),
            command=self._pick_custom_pen_color,
        )
        self.btn_pen_custom_color.pack(side="left", padx=(4, 0))
        ModernTooltip(self.btn_pen_custom_color, "Özel kalem rengi seç")

        self._update_pen_preview()

    def set_pen_nib(self, nib_key: str):
        self.pen_nib = nib_key
        for k, _, tip in PEN_NIB_SPECS:
            if k == nib_key:
                self.pen_nib_var.set(tip)
                break
        for k, btn in self.pen_nib_btns.items():
            is_act = k == nib_key
            btn.configure(
                fg_color=COLORS["peach_bg"] if is_act else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_act else COLORS["sand_hover"],
                border_color=COLORS["peach_border"] if is_act else COLORS["sand_border"],
                text_color=COLORS["peach_text"] if is_act else COLORS["sand_text"],
            )
        if self.pen_eraser_mode:
            self.toggle_pen_eraser()
        self._update_pen_preview()

    def _on_pen_nib_change(self, label_or_key: str):
        nib_key = PEN_NIB_TYPES.get(label_or_key, label_or_key if label_or_key in self.pen_nib_btns else "round")
        self.set_pen_nib(nib_key)

    def set_pen_width(self, value: float):
        self.pen_width = max(1.0, round(float(value), 1))
        self.pen_width_slider.set(self.pen_width)
        self._sync_thickness_widgets()

    def _on_pen_width_change(self, value: float):
        self.pen_width = max(1.0, round(float(value), 1))
        self._sync_thickness_widgets()

    def _sync_thickness_widgets(self):
        w_int = int(round(self.pen_width))
        self.lbl_pen_width.configure(text=f"{w_int} pt")
        for val, btn in self.pen_thick_btns.items():
            is_act = w_int == val
            btn.configure(
                fg_color=COLORS["peach_bg"] if is_act else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_act else COLORS["sand_hover"],
                border_color=COLORS["peach_border"] if is_act else COLORS["sand_border"],
            )
        self._update_pen_preview()

    def _build_shape_bar(self):
        self.shape_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            height=36,
        )
        row = ctk.CTkFrame(self.shape_bar, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)

        ctk.CTkLabel(
            row,
            text="Çizgi Kalınlığı:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))

        self.shape_thick_btns: dict[int, ctk.CTkButton] = {}
        for thick_val, tip_txt in SHAPE_THICKNESS_PRESETS:
            is_act = int(round(self.shape_width)) == thick_val
            tb = ctk.CTkButton(
                row,
                text="",
                image=self.icons[f"thick_{thick_val}"],
                command=lambda v=thick_val: self.set_shape_width(v),
                width=28,
                height=24,
                corner_radius=7,
                fg_color=COLORS["peach_bg"] if is_act else COLORS["sand_bg"],
                hover_color=COLORS["peach_hover"] if is_act else COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["peach_border"] if is_act else COLORS["sand_border"],
            )
            tb.pack(side="left", padx=2)
            ModernTooltip(tb, tip_txt)
            self.shape_thick_btns[thick_val] = tb

        self.shape_width_slider = ctk.CTkSlider(
            row,
            from_=1,
            to=16,
            number_of_steps=15,
            width=82,
            button_color=COLORS["peach_accent"],
            progress_color=COLORS["peach_border"],
            command=self._on_shape_width_change,
        )
        self.shape_width_slider.pack(side="left", padx=(6, 4))
        self.shape_width_slider.set(self.shape_width)

        self.lbl_shape_width = ctk.CTkLabel(
            row,
            text=f"{int(round(self.shape_width))} pt",
            width=34,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_shape_width.pack(side="left", padx=(2, 10))

        ctk.CTkLabel(
            row,
            text="Renk:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 4))

        self.shape_color_btns: dict[str, ctk.CTkButton] = {}
        for hx, cname in PEN_COLORS:
            cb = ctk.CTkButton(
                row,
                text="",
                width=18,
                height=18,
                corner_radius=9,
                fg_color=hx,
                hover_color=hx,
                border_width=2 if hx.lower() == self.shape_color.lower() else 0,
                border_color=COLORS["text_main"],
                command=lambda c=hx: self.set_shape_color(c),
            )
            cb.pack(side="left", padx=2)
            ModernTooltip(cb, f"Şekil Rengi: {cname}")
            self.shape_color_btns[hx] = cb

        self.btn_shape_custom_color = ctk.CTkButton(
            row,
            text="🎨",
            width=26,
            height=24,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(size=12),
            command=self._pick_custom_shape_color,
        )
        self.btn_shape_custom_color.pack(side="left", padx=(4, 10))
        ModernTooltip(self.btn_shape_custom_color, "Özel şekil rengi seç")

        self.btn_shape_dashed = ctk.CTkButton(
            row,
            text="Kesikli",
            width=64,
            height=24,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            command=self.toggle_shape_dashed,
        )
        self.btn_shape_dashed.pack(side="left", padx=2)
        self._style_action_btn(self.btn_shape_dashed, self.shape_dashed, inactive_fg=COLORS["sand_bg"])
        ModernTooltip(self.btn_shape_dashed, "Kesik çizgili kenar / ok stili")

        self.btn_shape_filled = ctk.CTkButton(
            row,
            text="İçi Dolu",
            width=66,
            height=24,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            command=self.toggle_shape_filled,
        )
        self.btn_shape_filled.pack(side="left", padx=2)
        self._style_action_btn(self.btn_shape_filled, self.shape_filled, inactive_fg=COLORS["sand_bg"])
        ModernTooltip(self.btn_shape_filled, "Dikdörtgen ve Elips için yarı saydam renk dolgusu")

        btn_shape_undo = ctk.CTkButton(
            row,
            text="↩ Geri Al",
            command=self.undo_last_ink,
            width=76,
            height=24,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        btn_shape_undo.pack(side="right", padx=(4, 0))
        ModernTooltip(btn_shape_undo, "Son şekli veya çizimi geri al (Ctrl+Z)")

        self.btn_shape_eraser = ctk.CTkButton(
            row,
            text="Silgi",
            image=self.icons["eraser"],
            compound="left",
            command=self.toggle_pen_eraser,
            width=68,
            height=24,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_shape_eraser.pack(side="right", padx=2)
        ModernTooltip(self.btn_shape_eraser, "Eklenen şekil, ok veya çizimin kenarına tıklayarak sil")

    def set_shape_tool(self, shape_kind: str):
        self.shape_kind = shape_kind
        if self.pen_eraser_mode:
            self.pen_eraser_mode = False
            self._sync_eraser_buttons()
        self.set_interaction_mode("shape")

    def set_shape_width(self, value: float):
        self.shape_width = max(1.0, round(float(value), 1))
        self.shape_width_slider.set(self.shape_width)
        self._sync_shape_width_widgets()

    def _on_shape_width_change(self, value: float):
        self.shape_width = max(1.0, round(float(value), 1))
        self._sync_shape_width_widgets()

    def _sync_shape_width_widgets(self):
        w_int = int(round(self.shape_width))
        self.lbl_shape_width.configure(text=f"{w_int} pt")
        for val, btn in self.shape_thick_btns.items():
            self._style_action_btn(btn, w_int == val, inactive_fg=COLORS["sand_bg"])

    def set_shape_color(self, hex_color: str):
        self.shape_color = hex_color
        for hx, btn in self.shape_color_btns.items():
            btn.configure(border_width=2 if hx.lower() == hex_color.lower() else 0)
        is_preset = any(hx.lower() == hex_color.lower() for hx in self.shape_color_btns)
        self.btn_shape_custom_color.configure(
            fg_color=COLORS["sand_bg"] if is_preset else hex_color,
            border_color=COLORS["sand_border"] if is_preset else COLORS["text_main"],
        )
        if self.pen_eraser_mode:
            self.toggle_pen_eraser()

    def _pick_custom_shape_color(self):
        _, hex_val = colorchooser.askcolor(color=self.shape_color, title="Şekil Rengi Seçin", parent=self)
        if hex_val:
            self.set_shape_color(hex_val)

    def toggle_shape_dashed(self):
        self.shape_dashed = not self.shape_dashed
        self._style_action_btn(self.btn_shape_dashed, self.shape_dashed, inactive_fg=COLORS["sand_bg"])

    def toggle_shape_filled(self):
        self.shape_filled = not self.shape_filled
        self._style_action_btn(self.btn_shape_filled, self.shape_filled, inactive_fg=COLORS["sand_bg"])

    def _build_measure_bar(self):
        """Ölçüm araçları (Mesafe, Çevre, Alan) için bağlamsal ayar ve canlı sonuç çubuğu."""
        self.measure_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
            height=42,
        )
        row = ctk.CTkFrame(self.measure_bar, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=5)

        ctk.CTkLabel(
            row,
            text="Ölçüm:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left", padx=(0, 6))

        self._measure_bar_btns: dict[str, ctk.CTkButton] = {}
        for mk, mlbl in (("distance", "Mesafe"), ("perimeter", "Çevre"), ("area", "Alan")):
            b = ctk.CTkButton(
                row,
                text=mlbl,
                image=self.icons[f"measure_{'dist' if mk == 'distance' else ('perim' if mk == 'perimeter' else 'area')}"],
                compound="left",
                command=lambda k=mk: self.start_measure_tool(k),
                width=78,
                height=26,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            )
            b.pack(side="left", padx=2)
            self._measure_bar_btns[mk] = b

        self._add_toolbar_sep(row)
        ctk.CTkLabel(
            row,
            text="Birim:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 4))
        self.cmb_measure_unit = ctk.CTkComboBox(
            row,
            values=["cm", "mm", "m", "in", "pt"],
            width=66,
            height=26,
            state="readonly",
            command=lambda v: self._on_measure_unit_or_scale_change(unit=v),
        )
        self.cmb_measure_unit.set(self.measure_unit)
        self.cmb_measure_unit.pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            row,
            text="Ölçek:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 4))
        self.cmb_measure_scale = ctk.CTkComboBox(
            row,
            values=["1:1", "1:10", "1:20", "1:50", "1:100", "1:200", "1:500"],
            width=82,
            height=26,
            state="readonly",
            command=lambda v: self._on_measure_unit_or_scale_change(scale_str=v),
        )
        self.cmb_measure_scale.set("1:1")
        self.cmb_measure_scale.pack(side="left", padx=(0, 10))

        self.lbl_measure_readout = ctk.CTkLabel(
            row,
            text="Noktaları seçerek ölçüm yapın (Çoklu noktada bitirmek için çift tıklayın / Sağ tık)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color="#0284C7",
        )
        self.lbl_measure_readout.pack(side="left", padx=4)

        ctk.CTkButton(
            row,
            text="Kapat",
            width=58,
            height=26,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            command=lambda: self.set_interaction_mode("select"),
        ).pack(side="right", padx=(4, 0))

    def _on_measure_unit_or_scale_change(self, unit: str | None = None, scale_str: str | None = None):
        if unit:
            self.measure_unit = unit
        if scale_str and ":" in scale_str:
            try:
                num, den = scale_str.split(":", 1)
                self.measure_scale = max(1e-4, float(den.strip()) / max(1e-4, float(num.strip())))
            except Exception:
                pass
        if getattr(self, "_active_measure", None) is not None and hasattr(self, "_update_live_measure_readout"):
            self._update_live_measure_readout()

    def _build_tts_bar(self):
        """Windows yerleşik sesli okuma oynatma, duraklatma, hız ve ses seçim çubuğu."""
        self.tts_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
            height=42,
        )
        row = ctk.CTkFrame(self.tts_bar, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=5)

        self._tts_lbl_title = ctk.CTkLabel(
            row,
            text="🔊 Sesli Okuma:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self._tts_lbl_title.pack(side="left", padx=(0, 6))

        self.btn_tts_play = ctk.CTkButton(
            row,
            text="▶ Başlat",
            width=86,
            height=26,
            corner_radius=6,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self.toggle_read_aloud_play_pause,
        )
        self.btn_tts_play.pack(side="left", padx=2)

        ctk.CTkButton(
            row,
            text="⏹ Durdur",
            width=74,
            height=26,
            corner_radius=6,
            fg_color=COLORS["rose_bg"],
            hover_color=COLORS["rose_hover"],
            text_color=COLORS["rose_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self.stop_read_aloud,
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            row,
            text="⏮",
            width=30,
            height=26,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=lambda: self.skip_read_aloud(-1),
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            row,
            text="⏭",
            width=30,
            height=26,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            command=lambda: self.skip_read_aloud(1),
        ).pack(side="left", padx=(2, 8))

        self._tts_lbl_rate = ctk.CTkLabel(row, text="Hız:", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_muted"])
        self._tts_lbl_rate.pack(side="left", padx=(0, 4))
        self.cmb_tts_rate = ctk.CTkComboBox(
            row,
            values=["0.8x", "0.9x", "1.0x", "1.1x", "1.2x", "1.4x", "1.6x", "2.0x"],
            width=68,
            height=26,
            state="readonly",
            command=self._on_tts_rate_change,
        )
        self.cmb_tts_rate.set("1.0x")
        self.cmb_tts_rate.pack(side="left", padx=(0, 8))

        self._tts_lbl_lang = ctk.CTkLabel(row, text="Dil:", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_muted"])
        self._tts_lbl_lang.pack(side="left", padx=(0, 4))
        self.cmb_tts_lang = ctk.CTkComboBox(
            row,
            values=["Otomatik", "Türkçe", "İngilizce"],
            width=96,
            height=26,
            state="readonly",
            command=self._on_tts_lang_change,
        )
        self.cmb_tts_lang.set("Otomatik")
        self.cmb_tts_lang.pack(side="left", padx=(0, 8))

        self._tts_lbl_voice = ctk.CTkLabel(row, text="Ses:", font=ctk.CTkFont(family=FONT_FAMILY, size=11), text_color=COLORS["text_muted"])
        self._tts_lbl_voice.pack(side="left", padx=(0, 4))
        self.cmb_tts_voice = ctk.CTkComboBox(
            row,
            values=["✨ Doğal Kadın Sesi (TR / EN)"],
            width=210,
            height=26,
            state="readonly",
            command=self._on_tts_voice_change,
        )
        self.cmb_tts_voice.set("✨ Doğal Kadın Sesi (TR / EN)")
        self.cmb_tts_voice.pack(side="left", padx=(0, 10))

        self.lbl_tts_status = ctk.CTkLabel(
            row,
            text="Hazır",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        )
        self.lbl_tts_status.pack(side="left", fill="x", padx=4)

        ctk.CTkButton(
            row,
            text="✕",
            width=26,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["rose_bg"],
            text_color=COLORS["text_main"],
            command=self.close_read_aloud_bar,
        ).pack(side="right")

    def _build_find_bar(self):
        self.find_bar = FindBarWidget(
            self,
            on_search=self._run_document_search,
            on_prev=self._find_prev_match,
            on_next=self._find_next_match,
            on_close=self.close_find_bar,
        )

    def _sync_top_bars_visibility(self):
        """Sekmeli şerit üst çubuk, belge sekmeleri ve bağlamsal çubukların yerleşim sırasını yönetir."""
        all_sub = (
            self.tab_bar, self.sticky_bar, self.pen_bar, self.shape_bar,
            self.measure_bar, self.tts_bar, self.find_bar,
        )
        if self.is_fullscreen:
            self._ribbon_flyout_open = False
            self._cancel_hide_ribbon_flyout()
            if self.toolbar.winfo_manager() == "place":
                self.toolbar.place_forget()
            for bar in (self.ribbon_tabs_bar, self.toolbar, *all_sub):
                if bar.winfo_manager():
                    bar.pack_forget()
            return

        for bar in all_sub:
            if bar.winfo_manager():
                bar.pack_forget()

        if not self.ribbon_tabs_bar.winfo_manager():
            self.ribbon_tabs_bar.pack(fill="x", side="top", before=self.paned_window)

        show_pinned_ribbon = (
            getattr(self, "_ui_toolbar_mode", "standard") == "standard"
            and getattr(self, "_ribbon_pinned", True)
        )
        if show_pinned_ribbon:
            self._ribbon_flyout_open = False
            if self.toolbar.winfo_manager() == "place":
                self.toolbar.place_forget()
            self.toolbar.pack(fill="x", side="top", before=self.paned_window)
        else:
            if self.toolbar.winfo_manager() == "pack":
                self.toolbar.pack_forget()
            if getattr(self, "_ui_toolbar_mode", "standard") == "compact" or not getattr(self, "_ribbon_flyout_open", False):
                if self.toolbar.winfo_manager() == "place":
                    self.toolbar.place_forget()
                self._ribbon_flyout_open = False
            else:
                self._position_ribbon_flyout()

        if self._tab_order:
            self.tab_bar.pack(fill="x", side="top", before=self.paned_window)

        if self.interaction_mode == "pen":
            self.pen_bar.pack(fill="x", side="top", before=self.paned_window)
        elif self.interaction_mode == "shape":
            self.shape_bar.pack(fill="x", side="top", before=self.paned_window)
        elif self.interaction_mode == "sticky":
            self.sticky_bar.pack(fill="x", side="top", before=self.paned_window)
        elif self.interaction_mode == "measure":
            self.measure_bar.pack(fill="x", side="top", before=self.paned_window)

        if getattr(self, "_tts_bar_visible", False):
            self.tts_bar.pack(fill="x", side="top", before=self.paned_window)

        if self._find_bar_visible:
            self.find_bar.pack(fill="x", side="top", before=self.paned_window)

        if getattr(self, "_ribbon_flyout_open", False):
            self.toolbar.lift()

    def toggle_find_bar(self):
        if self._find_bar_visible:
            self.close_find_bar()
        else:
            self.open_find_bar()

    def open_find_bar(self):
        if self.is_fullscreen:
            return
        if not self._find_bar_visible:
            self._find_bar_visible = True
            self._sync_top_bars_visibility()
            self.btn_find.configure(fg_color=COLORS["peach_bg"], border_color=COLORS["peach_border"])
        self.find_bar.focus_search()

    def close_find_bar(self):
        self._find_gen += 1
        self.find_bar.cancel_pending()
        if self._find_bar_visible:
            self._find_bar_visible = False
            self._sync_top_bars_visibility()
            self.btn_find.configure(fg_color=COLORS["find_bg"], border_color=COLORS["find_border"])
        self._find_matches.clear()
        self._find_current_idx = -1
        self.canvas.delete("find_highlight")
        self.canvas.focus_set()

    def set_pen_color(self, hex_color: str):
        self.pen_color = hex_color
        for hx, btn in self.pen_color_btns.items():
            btn.configure(border_width=2 if hx.lower() == hex_color.lower() else 0)
        is_preset = any(hx.lower() == hex_color.lower() for hx in self.pen_color_btns)
        self.btn_pen_custom_color.configure(
            fg_color=COLORS["sand_bg"] if is_preset else hex_color,
            border_color=COLORS["sand_border"] if is_preset else COLORS["text_main"],
        )
        if self.pen_eraser_mode:
            self.toggle_pen_eraser()
        self._update_pen_preview()

    def _pick_custom_pen_color(self):
        _, hex_val = colorchooser.askcolor(color=self.pen_color, title="Kalem Rengi Seçin", parent=self)
        if hex_val:
            self.set_pen_color(hex_val)

    def _sync_eraser_buttons(self):
        for btn_attr, inact_fg in (
            ("btn_pen_eraser", COLORS["sand_bg"]),
            ("btn_shape_eraser", COLORS["sand_bg"]),
            ("btn_draw_eraser", "transparent"),
            ("btn_home_eraser", "transparent"),
            ("btn_compact_eraser", "transparent"),
        ):
            btn = getattr(self, btn_attr, None)
            if btn is not None:
                self._style_action_btn(
                    btn,
                    self.pen_eraser_mode,
                    inactive_fg=inact_fg,
                    active_style="rose",
                )

    def toggle_pen_eraser(self):
        self.pen_eraser_mode = not self.pen_eraser_mode
        self._sync_eraser_buttons()
        if self.pen_eraser_mode:
            if self.interaction_mode in ("pen", "shape"):
                self.canvas.configure(cursor="circle")
                self.status_label.configure(text="Silgi Modu: Silmek istediğiniz çizim, şekil veya oka tıklayın.")
        else:
            if self.interaction_mode == "pen":
                self.canvas.configure(cursor="pencil")
                self.status_label.configure(text="Kalem Modu: Sayfada istediğiniz yere çizim yapın (Geri al: Ctrl+Z, Çıkış: ESC).")
            elif self.interaction_mode == "shape":
                self.canvas.configure(cursor="tcross")
                shape_lbl = dict((k, lbl) for k, lbl, _ in SHAPE_TOOL_SPECS).get(self.shape_kind, "Şekil")
                self.status_label.configure(text=f"Şekil Modu ({shape_lbl}): Sürükleyerek ekleyin (Shift: Orantılı/45°, Çıkış: ESC).")

    def _update_pen_preview(self):
        if not hasattr(self, "pen_preview_canvas"):
            return
        c = self.pen_preview_canvas
        c.delete("all")
        w, h = 28, 24
        cx, cy = w / 2, h / 2
        if self.pen_nib == "calligraphy":
            r = min(8.0, max(2.5, self.pen_width * 0.55))
            c.create_polygon(cx - r, cy + r * 0.5, cx + r * 0.3, cy - r * 0.8, cx + r, cy - r * 0.5, cx - r * 0.3, cy + r * 0.8, fill=self.pen_color, outline=self.pen_color)
        elif self.pen_nib == "highlighter":
            bar_h = min(14.0, max(6.0, self.pen_width * 0.85))
            c.create_rectangle(4, cy - bar_h / 2, w - 4, cy + bar_h / 2, fill=self.pen_color, outline="", stipple="gray50")
        elif self.pen_nib == "dashed":
            lw = min(6.0, max(1.5, self.pen_width * 0.45))
            c.create_line(3, cy, w - 3, cy, fill=self.pen_color, width=lw, dash=(5, 3), capstyle=tk.ROUND)
        elif self.pen_nib == "dotted":
            lw = min(6.0, max(1.5, self.pen_width * 0.45))
            c.create_line(4, cy, w - 3, cy, fill=self.pen_color, width=lw, dash=(1, 4), capstyle=tk.ROUND)
        else:
            r = min(9.0, max(1.5, self.pen_width * 0.5))
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=self.pen_color, outline="")

    def set_sticky_color(self, color_key: str):
        self.sticky_color_key = color_key
        for k, btn in self.sticky_color_btns.items():
            btn.configure(border_width=2 if k == color_key else 0)
        if self.interaction_mode != "sticky":
            self.set_interaction_mode("sticky")

    def _cancel_active_stroke(self):
        self._active_stroke = None
        self._active_shape = None
        self._active_crop_box = None
        self._active_measure = None
        self._erasing_drag = False
        if hasattr(self, "canvas"):
            self.canvas.delete("active_ink_preview")
            self.canvas.delete("active_shape_preview")
            self.canvas.delete("active_crop_preview")
            self.canvas.delete("active_measure_preview")

    def set_interaction_mode(self, mode: str):
        self.interaction_mode = mode
        self._close_freetext_editor()
        if mode != "form" and hasattr(self, "_close_widget_editor"):
            self._close_widget_editor()
        if mode != "stamp_place":
            self._pending_stamp_payload = None
        self._cancel_active_stroke()
        self.canvas.delete("annot_hover")
        self.canvas.delete("link_hover")
        self._last_hover_xref = None
        self._last_hover_link = None

        mapping = {
            "select": self.btn_tool_select,
            "edit_text": self.btn_tool_edit_text,
            "freetext": self.btn_tool_freetext,
            "sticky": self.btn_tool_sticky,
            "pen": self.btn_tool_pen,
        }
        for m, btn in mapping.items():
            self._style_action_btn(btn, m == mode, inactive_fg="transparent")
        for cm_k, c_btn in getattr(self, "_compact_mode_btns", {}).items():
            if c_btn.winfo_exists():
                self._style_action_btn(c_btn, cm_k == mode, inactive_fg="transparent")

        if getattr(self, "_home_snap_btn", None) is not None:
            self._style_action_btn(self._home_snap_btn, mode == "snapshot", inactive_fg="transparent")
        if getattr(self, "_home_table_btn", None) is not None:
            self._style_action_btn(self._home_table_btn, mode == "table_crop", inactive_fg="transparent")
        for hw_btn_attr in ("_home_hw_btn", "_comment_hw_btn", "_draw_hw_btn"):
            hw_btn = getattr(self, hw_btn_attr, None)
            if hw_btn is not None:
                self._style_action_btn(hw_btn, mode == "handwriting_crop", inactive_fg="transparent")
        if getattr(self, "_draw_pen_btn", None) is not None:
            self._style_action_btn(self._draw_pen_btn, mode == "pen", inactive_fg="transparent")
        for sk, sbtn in getattr(self, "shape_tool_btns", {}).items():
            self._style_action_btn(sbtn, mode == "shape" and sk == self.shape_kind, inactive_fg="transparent")
        for sk, sbtn in getattr(self, "_home_shape_mini_btns", {}).items():
            self._style_action_btn(sbtn, mode == "shape" and sk == self.shape_kind, inactive_fg="transparent")
        for cm, cbtn in getattr(self, "_comment_tool_btns", {}).items():
            self._style_action_btn(cbtn, cm == mode, inactive_fg="transparent")
        for fm, fbtn in getattr(self, "_form_tool_btns", {}).items():
            self._style_action_btn(fbtn, fm == mode, inactive_fg="transparent")
        for mk, mbtn in getattr(self, "_measure_tool_btns", {}).items():
            self._style_action_btn(mbtn, mode == "measure" and mk == self.measure_kind, inactive_fg="transparent")
        for mk, mbtn in getattr(self, "_measure_bar_btns", {}).items():
            self._style_action_btn(mbtn, mode == "measure" and mk == self.measure_kind, inactive_fg=COLORS["sand_bg"])

        if mode not in ("pen", "shape") and self.pen_eraser_mode:
            self.pen_eraser_mode = False
            self._sync_eraser_buttons()
        self._sync_top_bars_visibility()
        if hasattr(self, "_draw_interactive_overlays"):
            self._draw_interactive_overlays()

        if mode == "select":
            self.canvas.configure(cursor="xterm")
            self.status_label.configure(text="Metin Seç modu: Metin seçin, form alanı tıklayın veya kutu/imzayı taşıyıp boyutlandırın.")
        elif mode == "measure":
            self.canvas.configure(cursor="crosshair")
            m_lbl = {"distance": "Mesafe", "perimeter": "Çevre", "area": "Alan"}.get(self.measure_kind, "Ölçüm")
            tip = "Sürükleyin veya iki nokta tıklayın" if self.measure_kind == "distance" else "Noktaları tıklayın; bitirmek için çift tıklayın / Sağ tık"
            self.status_label.configure(text=f"Ölçüm Modu ({m_lbl}, {self.measure_unit}): {tip} (ESC ile çık).")
        elif mode == "table_crop":
            self.canvas.configure(cursor="crosshair")
            self.status_label.configure(text="Tablo Seç Modu: Excel/CSV'ye aktarmak istediğiniz tablo alanını sürükleyip seçin (ESC ile iptal).")
        elif mode == "handwriting_crop":
            self.canvas.configure(cursor="crosshair")
            self.status_label.configure(text="✍ El Yazısı Seç Modu: Düz metne çevirmek istediğiniz el yazısı alanını sürükleyip seçin (ESC ile iptal).")
        elif mode == "form":
            self.canvas.configure(cursor="hand2")
            self.status_label.configure(text="Form Doldur Modu: Vurgulanan mavi kutulara tıklayıp form alanlarını doldurun (ESC ile çık).")
        elif mode == "stamp_place":
            self.canvas.configure(cursor="tcross")
            lbl = (self._pending_stamp_payload or {}).get("label", "İmza / Damga")
            self.status_label.configure(text=f"Yerleştirme Modu ({lbl}): Belge üzerinde bırakmak istediğiniz noktaya tıklayın (ESC ile iptal).")
        elif mode == "snapshot":
            self.canvas.configure(cursor="crosshair")
            self.status_label.configure(text="Ekran Kırp (Snapshot) Modu: Panoya kopyalamak istediğiniz bölgeyi sürükleyip seçin (ESC ile çık).")
        elif mode == "redact":
            self.canvas.configure(cursor="crosshair")
            self.status_label.configure(text="Kalıcı Sansür Modu: Altındaki metin ve pikselleri yok edilecek bölgeyi sürükleyip seçin (ESC ile çık).")
        elif mode == "edit_text":
            self.canvas.configure(cursor="xterm")
            self.status_label.configure(text="Metin Düzenle Modu: PDF içindeki herhangi bir satır/cümleye tıklayıp metni değiştirin (ESC ile çık).")
        elif mode == "freetext":
            self.canvas.configure(cursor="tcross")
            self.status_label.configure(text="Metin Kutusu Modu: Boş yere tıklayıp yazın; kutu kenarından sürükleyip taşıyabilirsiniz (ESC ile çık).")
        elif mode == "sticky":
            self.canvas.configure(cursor="plus")
            self.status_label.configure(text="Yapışkan Not Modu: Sayfada istediğiniz yere tıklayıp modern not bırakın (ESC ile çık).")
        elif mode == "shape":
            if self.pen_eraser_mode:
                self.canvas.configure(cursor="circle")
                self.status_label.configure(text="Silgi Modu: Silmek istediğiniz şekil, ok veya çizime tıklayın.")
            else:
                self.canvas.configure(cursor="tcross")
                shape_lbl = dict((k, lbl) for k, lbl, _ in SHAPE_TOOL_SPECS).get(self.shape_kind, "Şekil")
                self.status_label.configure(text=f"Şekil Modu ({shape_lbl}): Sürükleyerek çizin (Shift: Orantılı/45°, Geri al: Ctrl+Z, Çıkış: ESC).")
        elif mode == "pen":
            if self.pen_eraser_mode:
                self.canvas.configure(cursor="circle")
                self.status_label.configure(text="Silgi Modu: Silmek istediğiniz kalem çizgisine tıklayın veya üzerinden geçin.")
            else:
                self.canvas.configure(cursor="pencil")
                self.status_label.configure(text="Kalem Modu: Sayfada istediğiniz yere çizim yapın (Geri al: Ctrl+Z, Çıkış: ESC).")

    def _set_canvas_cursor(self, cursor_name: str):
        if cursor_name != self._current_canvas_cursor:
            self._current_canvas_cursor = cursor_name
            self.canvas.configure(cursor=cursor_name)

    def _mark_unsaved(self, state: bool = True, force_ui: bool = False):
        prev = self.has_unsaved_annots
        self.has_unsaved_annots = state
        tab_changed = False
        if self._active_tab_id and self._active_tab_id in self._tabs:
            if self._tabs[self._active_tab_id].get("has_unsaved_annots") != state:
                self._tabs[self._active_tab_id]["has_unsaved_annots"] = state
                tab_changed = True
        if prev == state and not tab_changed and not force_ui:
            return
        if tab_changed or force_ui:
            self._render_tab_bar()
        self.lbl_unsaved.configure(text="• Kaydedilmemiş" if state else "")
        if state:
            self.btn_save_pdf.configure(
                text="• Kaydet",
                fg_color="#FEF3C7",
                hover_color="#FDE68A",
                border_width=1,
                border_color="#F59E0B",
                text_color="#92400E",
            )
        else:
            self.btn_save_pdf.configure(
                text="Kaydet",
                fg_color="transparent",
                hover_color=COLORS["sage_hover"],
                border_width=0,
                border_color=COLORS["sage_border"],
                text_color=COLORS["sage_text"],
            )
