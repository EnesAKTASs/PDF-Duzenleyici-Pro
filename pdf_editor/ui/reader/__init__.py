"""Modüler PDF Okuyucu arayüz bileşenleri."""

from pdf_editor.ui.reader.document_mixin import ReaderDocumentMixin
from pdf_editor.ui.reader.interaction_mixin import ReaderInteractionMixin
from pdf_editor.ui.reader.layout_mixin import ReaderLayoutMixin
from pdf_editor.ui.reader.toolbar_mixin import ReaderToolbarMixin
from pdf_editor.ui.reader.translation_ocr_mixin import ReaderTranslationOcrMixin
from pdf_editor.ui.reader.viewport_mixin import ReaderViewportMixin

__all__ = [
    "ReaderDocumentMixin",
    "ReaderInteractionMixin",
    "ReaderLayoutMixin",
    "ReaderToolbarMixin",
    "ReaderTranslationOcrMixin",
    "ReaderViewportMixin",
]
