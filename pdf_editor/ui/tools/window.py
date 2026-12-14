"""PDF Düzenleme Araçları Penceresi — 5 sekmeli modüler araç koordinatörü."""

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
    TAB_WATERMARK_TITLE,
    get_resource_path,
)
from pdf_editor.ui.icons import apply_crisp_window_icon
from pdf_editor.ui.tools.tab_compress import CompressTab
from pdf_editor.ui.tools.tab_convert import ConvertTab
from pdf_editor.ui.tools.tab_grid import GridArrangeTab
from pdf_editor.ui.tools.tab_merge import MergeTab
from pdf_editor.ui.tools.tab_watermark import WatermarkTab
from pdf_editor.ui.widgets import UiDispatcher


class PDFToolsWindow(ctk.CTkToplevel):
    """Ana okuyucu ekranından bağımsız olarak açılabilen PDF Düzenleme Araçları Penceresi."""

    def __init__(self, master=None):
        super().__init__(master)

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

        self.active_tab_name = TAB_GRID_TITLE

        self.status_bar = ctk.CTkLabel(
            self,
            text="Hazır",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_muted"],
        )
        self.status_bar.pack(fill="x", padx=22, pady=(0, 10))

        self.grid_tab = GridArrangeTab(self.tab_grid, self, self.set_status)
        self.merge_tab = MergeTab(self.tab_merge, self.set_status, window=self)
        self.compress_tab = CompressTab(self.tab_compress, self, self.set_status)
        self.convert_tab = ConvertTab(self.tab_convert, self, self.set_status)
        self.watermark_tab = WatermarkTab(self.tab_watermark, self.set_status, window=self)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bring_to_front()
        # CustomTkinter ~200ms başlangıç kancası pencereyi arkaya atmasın diye açılışta bir kez daha öne al
        self.after(270, self._reassert_initial_front)

    def _reassert_initial_front(self):
        if self.winfo_exists() and self.state() == "normal":
            self.bring_to_front()

    def bring_to_front(self):
        """Araçlar penceresini küçültülmüşse açar, mutlaka en öne getirir ve odaklar."""
        try:
            if not self.winfo_exists():
                return
            if self.state() == "iconic":
                self.deiconify()
            self.lift()
            self.attributes("-topmost", True)
            self.focus_force()
            self.after(60, lambda: self.attributes("-topmost", False) if self.winfo_exists() else None)
        except Exception:
            pass

    def set_status(self, message: str):
        if self.winfo_exists():
            self.status_bar.configure(text=message)

    def _on_tab_change(self):
        new_tab = self.tabview.get()
        if self.active_tab_name == TAB_GRID_TITLE and new_tab != TAB_GRID_TITLE:
            if self.grid_tab.has_unsaved_changes():
                confirm = messagebox.askyesno(
                    "Kaydedilmemiş Değişiklikler",
                    "Görsel Sayfa Düzenleme sekmesinde kaydedilmemiş değişiklikleriniz var.\n\n"
                    "Bu değişiklikleri iptal edip sayfayı sıfırlamak istiyor musunuz?",
                )
                if confirm:
                    self.grid_tab.reset_workspace()
                    self.active_tab_name = new_tab
                else:
                    self.tabview.set(TAB_GRID_TITLE)
                    return
            else:
                self.active_tab_name = new_tab
        else:
            self.active_tab_name = new_tab

    def _on_close(self):
        self.dispatcher.stop()
        self.grid_tab.cleanup()
        self.destroy()
