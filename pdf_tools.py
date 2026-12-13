"""PDF Düzenleme Araçları — Geriye dönük uyumluluk ve bağımsız başlatma modülü."""

import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY, TURKISH_FIX_PAIRS
from pdf_editor.core.converter import (
    convert_office_via_libreoffice,
    find_libreoffice_path,
    fix_docx_turkish_chars,
    fix_turkish_text,
)
from pdf_editor.core.pdf_helpers import analyze_pdf_content, format_file_size
from pdf_editor.ui.tools.window import PDFToolsWindow
from pdf_editor.ui.widgets import RobustTooltip

__all__ = [
    "COLORS",
    "FONT_FAMILY",
    "PDFToolsWindow",
    "RobustTooltip",
    "TURKISH_FIX_PAIRS",
    "analyze_pdf_content",
    "convert_office_via_libreoffice",
    "find_libreoffice_path",
    "fix_docx_turkish_chars",
    "fix_turkish_text",
    "format_file_size",
]


if __name__ == "__main__":
    root = ctk.CTk()
    root.withdraw()
    tools = PDFToolsWindow(root)

    def _exit_standalone():
        tools._on_close()
        root.destroy()

    tools.protocol("WM_DELETE_WINDOW", _exit_standalone)
    root.mainloop()
