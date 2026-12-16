"""Ana PDF Okuyucu ve Anotasyon Uygulaması (SumatraPDFReaderApp)."""

from collections import OrderedDict
import bisect
import ctypes
import ctypes.wintypes as wintypes
import json
import math
import os
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk
from urllib.parse import urlparse
import webbrowser
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk
import pymupdf

from pdf_editor.config.theme import (
    COLORS,
    FONT_FAMILY,
    PEN_COLORS,
    PEN_DEFAULT_COLOR,
    PEN_NIB_SPECS,
    PEN_NIB_TYPES,
    PEN_THICKNESS_PRESETS,
    READING_THEMES,
    RIBBON_TAB_SPECS,
    SHAPE_DEFAULT_COLOR,
    SHAPE_THICKNESS_PRESETS,
    SHAPE_TOOL_SPECS,
    STICKY_THEMES,
    TAB_GRID_TITLE,
    UI_THEMES,
    apply_ui_palette,
    get_resource_path,
)
from pdf_editor.core.annotations import (
    apply_modern_sticky_appearance,
    collect_document_annotations,
    collect_page_annotation_items,
    create_image_stamp_annot,
    create_ink_annot,
    create_shape_annot,
    create_sticky_annot,
    create_sticky_annot_at_pdf_point,
    create_text_markup_annot,
    delete_annot_by_xref,
    extract_page_annotations,
    extract_page_links,
    extract_page_stamps,
    find_ink_at,
    flatten_document_annotations,
    flush_sticky_cache_to_doc,
    format_annotations_export,
    inspect_inline_text_style,
    move_annot_to_canvas_pos,
    mutate_page,
    offset_page_annotations,
    offset_page_links,
    offset_page_stamps,
    redact_pdf_regions,
    render_text_stamp_rgba,
    replace_pdf_text_inline,
    resize_annot_to_canvas_rect,
    scrub_document_metadata,
    upsert_freetext_annot,
)
from pdf_editor.core.forms import (
    apply_widget_value,
    extract_page_widgets,
    offset_page_widgets,
)
from pdf_editor.core.header_footer import (
    apply_header_footer,
    parse_page_range_spec,
)
from pdf_editor.core.history import (
    DocumentCommandHistory,
    PageSnapshot,
    capture_catalog_acro_state,
    capture_page_snapshot,
)
from pdf_editor.core.measure import (
    MEASURE_UNIT_SPECS,
    compute_distance_metrics,
    compute_polygon_area_and_perimeter,
    compute_polyline_perimeter,
    create_measurement_annot,
)
from pdf_editor.core.signatures import (
    SignatureStore,
    capture_page_snapshot_pil,
    copy_pil_image_to_clipboard,
)
from pdf_editor.core.table_export import (
    _render_region_for_table_ocr,
    export_tables_to_csv,
    export_tables_to_xlsx,
    extract_tables_from_document,
    extract_tables_from_page,
    extract_tables_from_region_image,
    tables_to_tsv,
)
from pdf_editor.core.tts_engine import (
    WindowsTTSEngine,
    download_and_install_piper_pack,
    get_tts_engine,
    is_piper_pack_ready,
    split_page_sentences,
)
from pdf_editor.core.ocr_engine import (
    apply_ocr_results_to_pdf_doc,
    get_cached_ocr_languages_fast,
    has_meaningful_page_text,
    ocr_pdf_source_pages,
    prewarm_ocr_daemon,
    shutdown_ocr_daemon,
)
from pdf_editor.core.pdf_helpers import (
    find_closest_sticky_theme,
    is_same_path,
)
from pdf_editor.core.session_state import ReadingSessionManager
from pdf_editor.core.single_instance import SingleInstanceServer
from pdf_editor.core.text_selection import (
    build_line_selection_rects,
    compute_selection_spans,
    extract_raw_page_text,
    extract_selected_string,
    find_nearest_char,
    find_word_bounds,
    offset_projected_text,
    project_page_text,
)
from pdf_editor.core.toc_extractor import extract_document_toc
from pdf_editor.services.pdf_operations import render_page_thumbnail_pil
from pdf_editor.services.translator import (
    DEFAULT_CONFIG_DIR,
    TRANSLATION_DIRECTIONS,
    TRANSLATOR_PROVIDERS,
    HybridTranslatorService,
    TranslationCache,
    TranslationConfigManager,
    TranslationError,
    build_translation_prompts,
    clean_pdf_selection_text,
    extract_selection_context,
    is_short_word_query,
    trigger_cancel_event,
)
from pdf_editor.ui.icons import apply_crisp_window_icon, create_modern_icons
from pdf_editor.ui.office_popups import (
    HeaderFooterDialog,
    InlineWidgetEditorPopup,
    SignaturePadDialog,
    SnapshotToastPopup,
    StampPickerDialog,
    TableExportDialog,
)
from pdf_editor.ui.popups import (
    FindBarWidget,
    FreeTextEditorPopup,
    InlineTextEditorPopup,
    SelectionToolbarPopup,
    StickyBubblePopup,
    TranslationBubblePopup,
    prompt_pdf_password,
)
from pdf_editor.config.version import APP_VERSION
from pdf_editor.services.updater import (
    RemoteUpdaterService,
    UpdateCheckResult,
    UpdateConfigManager,
    launch_restart_or_installer,
)
from pdf_editor.ui.translation_dialog import TranslationSettingsDialog
from pdf_editor.ui.update_dialog import RemoteUpdateDialog
from pdf_editor.ui.widgets import ModernTooltip, UiDispatcher

ctk.set_appearance_mode("Light")

MAX_RENDER_CACHE_BYTES = 180 * 1024 * 1024
PASSIVE_TAB_CACHE_BYTES = 24 * 1024 * 1024
MAX_RAW_TEXT_CACHE_PAGES = 60
MAX_PROJ_META_CACHE_PAGES = 36
THUMB_BATCH_SIZE = 60


def _build_reading_luts() -> dict[str, list[int]]:
    """Sepya ve Koyu okuma modları için hızlı 256'lı RGB renk arama tablolarını (LUT) oluşturur."""
    sepia_r = [int(28 + (v / 255.0) * (246 - 28)) for v in range(256)]
    sepia_g = [int(22 + (v / 255.0) * (236 - 22)) for v in range(256)]
    sepia_b = [int(16 + (v / 255.0) * (214 - 16)) for v in range(256)]

    dark_r = [int(26 + ((255 - v) / 255.0) * (232 - 26)) for v in range(256)]
    dark_g = [int(28 + ((255 - v) / 255.0) * (226 - 28)) for v in range(256)]
    dark_b = [int(34 + ((255 - v) / 255.0) * (214 - 34)) for v in range(256)]
    return {
        "sepia": sepia_r + sepia_g + sepia_b,
        "dark": dark_r + dark_g + dark_b,
    }


_READING_LUTS = _build_reading_luts()


def apply_reading_theme_to_pil(img: Image.Image, theme_key: str) -> Image.Image:
    """PIL RGB sayfa görüntüsüne göz koruyucu Sepya veya Koyu okuma filtresi uygular."""
    lut = _READING_LUTS.get(theme_key)
    if lut is None:
        return img
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img.point(lut)
