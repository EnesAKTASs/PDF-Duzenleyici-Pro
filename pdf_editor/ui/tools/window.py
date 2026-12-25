"""PDF Düzenleme Araçları Penceresi — Gecikmeli (Lazy) Sekme Kurulumu ve Anlık Açılış/Kapanış."""

from tkinter import messagebox
import os
import customtkinter as ctk

from pdf_editor.config.theme import (
    COLORS,
    FONT_FAMILY,
    TAB_COMPRESS_TITLE,
    TAB_CONVERT_TITLE,
    TAB_GRID_TITLE,
    TAB_MERGE_TITLE,
    TAB_SECURITY_TITLE,
    TAB_WATERMARK_TITLE,
    get_resource_path,
)
from pdf_editor.ui.icons import apply_crisp_window_icon
from pdf_editor.ui.tools.tab_compress import CompressTab
from pdf_editor.ui.tools.tab_convert import ConvertTab
from pdf_editor.ui.tools.tab_grid import GridArrangeTab
from pdf_editor.ui.tools.tab_merge import MergeTab
from pdf_editor.ui.tools.tab_security import SecurityTab
from pdf_editor.ui.tools.tab_watermark import WatermarkTab
from pdf_editor.ui.widgets import UiDispatcher


class PDFToolsWindow(ctk.CTkToplevel):
    """Ana okuyucu ekranından bağımsız veya sıcak önbellekli açılabilen PDF Düzenleme Araçları Penceresi."""

    def __init__(self, master=None):
        super().__init__(master)
        self._master_app = master
        self._theme_key: str = getattr(master, "app_ui_theme", "cream") if master is not None else "cream"
        self._front_job: str | None = None
        self._topmost_job: str | None = None
        self._destroying: bool = False

        self.title("PDF Düzenleme Araçları")
        self.geometry("1020x820")
        self.minsize(860, 700)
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
        self.dispatcher = UiDispatcher(self)

        self.tabview = ctk.CTkTabview(
            self,
            corner_radius=16,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
            segmented_button_fg_color=COLORS["tab_bg"],
            segmented_button_selected_color=COLORS["tab_selected"],
            segmented_button_selected_hover_color=COLORS["peach_hover"],
            segmented_button_unselected_color=COLORS["tab_bg"],
            segmented_button_unselected_hover_color=COLORS["tab_hover"],
            text_color=COLORS["text_main"],
            command=self._on_tab_change,
        )
        self.tabview.pack(fill="both", expand=True, padx=18, pady=(14, 8))

        self.tab_grid = self.tabview.add(TAB_GRID_TITLE)
        self.tab_merge = self.tabview.add(TAB_MERGE_TITLE)
        self.tab_compress = self.tabview.add(TAB_COMPRESS_TITLE)
        self.tab_convert = self.tabview.add(TAB_CONVERT_TITLE)
        self.tab_watermark = self.tabview.add(TAB_WATERMARK_TITLE)
        self.tab_security = self.tabview.add(TAB_SECURITY_TITLE)

        self.active_tab_name = TAB_GRID_TITLE

        self.status_bar = ctk.CTkLabel(
            self,
            text="Hazır",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_muted"],
        )
        self.status_bar.pack(fill="x", padx=22, pady=(0, 10))

        # İlk açılışta yalnızca aktif olan 1. sekmeyi kur; diğer 4 sekmeyi tıklandığında (lazy) oluştur (~3.5x hızlı açılış)
        self._grid_tab: GridArrangeTab = GridArrangeTab(self.tab_grid, self, self.set_status)
        self._merge_tab: MergeTab | None = None
        self._compress_tab: CompressTab | None = None
        self._convert_tab: ConvertTab | None = None
        self._watermark_tab: WatermarkTab | None = None
        self._security_tab: SecurityTab | None = None

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bring_to_front()
        self._front_job = self.after(240, self._reassert_initial_front)

    # ── Gecikmeli (Lazy) Sekme Erişimcileri (Doğrudan kod ve test erişimleriyle %100 uyumlu) ──

    @property
    def grid_tab(self) -> GridArrangeTab:
        return self._grid_tab

    @grid_tab.setter
    def grid_tab(self, val: GridArrangeTab):
        self._grid_tab = val

    @property
    def merge_tab(self) -> MergeTab:
        if self._merge_tab is None:
            self._merge_tab = MergeTab(self.tab_merge, self.set_status, window=self)
        return self._merge_tab

    @property
    def compress_tab(self) -> CompressTab:
        if self._compress_tab is None:
            self._compress_tab = CompressTab(self.tab_compress, self, self.set_status)
        return self._compress_tab

    @property
    def convert_tab(self) -> ConvertTab:
        if self._convert_tab is None:
            self._convert_tab = ConvertTab(self.tab_convert, self, self.set_status)
        return self._convert_tab

    @property
    def watermark_tab(self) -> WatermarkTab:
        if self._watermark_tab is None:
            self._watermark_tab = WatermarkTab(self.tab_watermark, self.set_status, window=self)
        return self._watermark_tab

    @property
    def security_tab(self) -> SecurityTab:
        if self._security_tab is None:
            self._security_tab = SecurityTab(self.tab_security, self, self.set_status)
        return self._security_tab

    def _ensure_tab_built(self, tab_title: str):
        if tab_title == TAB_MERGE_TITLE:
            _ = self.merge_tab
        elif tab_title == TAB_COMPRESS_TITLE:
            _ = self.compress_tab
        elif tab_title == TAB_CONVERT_TITLE:
            _ = self.convert_tab
        elif tab_title == TAB_WATERMARK_TITLE:
            _ = self.watermark_tab
        elif tab_title == TAB_SECURITY_TITLE:
            _ = self.security_tab

    def _cancel_window_jobs(self):
        for attr in ("_front_job", "_topmost_job", "_crisp_icon_job"):
            jid = getattr(self, attr, None)
            if jid is not None:
                try:
                    self.after_cancel(jid)
                except Exception:
                    pass
                setattr(self, attr, None)

    def _reassert_initial_front(self):
        self._front_job = None
        if not self._destroying and self.winfo_exists() and self.state() == "normal":
            self.bring_to_front()

    def bring_to_front(self):
        """Araçlar penceresini gizli/küçültülmüşse anında görünür yapar, en öne getirir ve odaklar."""
        try:
            if self._destroying or not self.winfo_exists():
                return
            if self.state() in ("iconic", "withdrawn"):
                self.deiconify()
            self.lift()
            self.attributes("-topmost", True)
            self.focus_force()
            if self._topmost_job is not None:
                try:
                    self.after_cancel(self._topmost_job)
                except Exception:
                    pass
            self._topmost_job = self.after(
                55,
                lambda: self._clear_topmost(),
            )
        except Exception:
            pass

    def _clear_topmost(self):
        self._topmost_job = None
        if not self._destroying and self.winfo_exists():
            try:
                self.attributes("-topmost", False)
            except Exception:
                pass

    def set_status(self, message: str):
        if not self._destroying and self.winfo_exists():
            self.status_bar.configure(text=message)

    def _on_tab_change(self):
        new_tab = self.tabview.get()
        self._ensure_tab_built(new_tab)
        if self.active_tab_name == TAB_GRID_TITLE and new_tab != TAB_GRID_TITLE:
            if self._grid_tab.has_unsaved_changes():
                confirm = messagebox.askyesno(
                    "Kaydedilmemiş Değişiklikler",
                    "Görsel Sayfa Düzenleme sekmesinde kaydedilmemiş değişiklikleriniz var.\n\n"
                    "Bu değişiklikleri iptal edip sayfayı sıfırlamak istiyor musunuz?",
                    parent=self,
                )
                if confirm:
                    self._grid_tab.reset_workspace()
                    self.active_tab_name = new_tab
                else:
                    self.tabview.set(TAB_GRID_TITLE)
                    return
            else:
                self.active_tab_name = new_tab
        else:
            self.active_tab_name = new_tab

    def _has_background_work(self) -> bool:
        return bool(
            getattr(self._grid_tab, "_is_busy_op", False)
            or (self._merge_tab is not None and self._merge_tab.is_merging)
            or (self._compress_tab is not None and (self._compress_tab.is_analyzing or self._compress_tab.is_compressing))
            or (self._convert_tab is not None and self._convert_tab.is_converting)
            or (self._watermark_tab is not None and self._watermark_tab.is_applying_wm)
            or (self._security_tab is not None and self._security_tab.is_working)
        )

    def _on_close(self):
        """
        Ana okuyucuya bağlıyken binlerce widget'ı yıkıp UI'yi dondurmak yerine pencereyi <1 ms içinde
        gizleyerek sıcak tutar; sonraki tıklamada anında açılır. Bağımsız modda ise hızlı yıkım yapar.
        """
        if self._destroying or not self.winfo_exists():
            return
        self._cancel_window_jobs()
        if self._master_app is not None and self._master_app.winfo_exists():
            self._grid_tab.pause_ui()
            try:
                self.withdraw()
                self._master_app.focus_force()
            except Exception:
                pass
            return
        self.shutdown_destroy()

    def shutdown_destroy(self):
        """Uygulama kapanışında veya tema değişiminde pencereyi WM yeniden-çizim fırtınası olmadan yıkar."""
        if self._destroying:
            return
        self._destroying = True
        self._cancel_window_jobs()
        try:
            if self.winfo_exists():
                self.withdraw()
        except Exception:
            pass
        self.dispatcher.stop()
        self._grid_tab.cleanup(for_destroy=True)
        try:
            if self.winfo_exists():
                self.destroy()
        except Exception:
            pass
