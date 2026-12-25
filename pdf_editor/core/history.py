"""Birleşik belge Geri Al / Yinele (Global Command Undo / Redo) motoru.

Sayfanın kendi PDF xref kimliğini değiştirmeden (`/Rotate`, `/Annots`, `/Contents`, `/Resources`
ve ilgili anotasyon sözlükleri ile `/AP/N` akışlarını) yakalayıp geri yükler. Bu sayede:
- Kalem, şekil/ok, vurgulama, silgi, yapışkan not, metin kutusu, sürükleyerek taşıma,
  sayfa döndürme, satır içi metin düzenleme ve OCR katmanı tek yığında geri alınıp yinelenir.
- Diğer sayfalardan bu sayfaya gelen iç bağlantılar (LINK_GOTO), TOC ve artımlı kayıt (saveIncr)
  hiç bozulmaz.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import re
import pymupdf

_logger = logging.getLogger(__name__)
_HISTORY_XREF_RE = re.compile(r"(\d+)\s+0\s+R")
_MAX_SNAPSHOT_IMAGE_STREAM_BYTES = 24 * 1024 * 1024


@dataclass
class PageSnapshot:
    page_idx: int
    pxref: int
    page_obj: str
    extra_objs: dict[int, str]
    streams: dict[int, bytes]
    annot_objs: dict[int, str]
    annot_ap_streams: dict[int, tuple[str, bytes]]
    sticky_entries: dict[int, dict]
    freetext_entries: dict[int, dict]
    rotation: int
    approx_bytes: int = 0
    raw_streams: dict[int, bytes] = field(default_factory=dict)


@dataclass
class HistoryEntry:
    label: str
    before: list[PageSnapshot]
    after: list[PageSnapshot]
    clear_text: bool = False
    layout_changed: bool = False
    approx_bytes: int = 0
    catalog_acro_before: tuple[str, str | None] | None = None
    catalog_acro_after: tuple[str, str | None] | None = None


@dataclass
class HistoryApplyResult:
    label: str
    page_indices: list[int] = field(default_factory=list)
    clear_text: bool = False
    layout_changed: bool = False


def _parse_xref_ref(val: str) -> int | None:
    if not val:
        return None
    parts = val.strip().split()
    if parts and parts[0].isdigit():
        x = int(parts[0])
        return x if x > 0 else None
    return None


def capture_page_snapshot(
    doc: pymupdf.Document,
    page_idx: int,
    sticky_cache: dict[int, dict] | None = None,
    freetext_meta: dict[int, dict] | None = None,
    *,
    include_contents: bool = True,
) -> PageSnapshot:
    """Hedef sayfanın tam PDF nesne/akış ve önbellek durumunu yakalar."""
    pg = doc[page_idx]
    pxref = pg.xref
    rotation = int(pg.rotation)
    page_obj = doc.xref_object(pxref)

    extra_objs: dict[int, str] = {}
    res_kind, res_val = doc.xref_get_key(pxref, "Resources")
    if res_kind == "xref":
        rx = _parse_xref_ref(res_val)
        if rx is not None:
            extra_objs[rx] = doc.xref_object(rx)
            for sub_key in ("Font", "XObject", "ExtGState"):
                fk, fv = doc.xref_get_key(rx, sub_key)
                if fk == "xref":
                    fx = _parse_xref_ref(fv)
                    if fx is not None:
                        extra_objs[fx] = doc.xref_object(fx)

    streams: dict[int, bytes] = {}
    raw_streams: dict[int, bytes] = {}
    if include_contents:
        for cx in pg.get_contents() or ():
            try:
                streams[cx] = doc.xref_stream(cx)
            except Exception:
                _logger.debug("Sayfa content akışı okunamadı (xref=%s)", cx, exc_info=True)

        # İç içe Form ve Image XObject (ve SMask) sözlük/akışlarını yakala:
        # Böylece PDF_REDACT_IMAGE_PIXELS ile pikselleri sansürlenen taranmış/JPEG sayfalar bile Ctrl+Z ile birebir geri gelir.
        visited_owners: set[int] = set()

        def _backup_image_stream(img_xref: int):
            if img_xref <= 0 or img_xref in raw_streams or not doc.xref_is_stream(img_xref):
                return
            try:
                raw_b = doc.xref_stream_raw(img_xref)
                if raw_b is not None and len(raw_b) <= _MAX_SNAPSHOT_IMAGE_STREAM_BYTES:
                    extra_objs[img_xref] = doc.xref_object(img_xref)
                    raw_streams[img_xref] = raw_b
                sm_k, sm_v = doc.xref_get_key(img_xref, "SMask")
                if sm_k == "xref":
                    sm_x = _parse_xref_ref(sm_v)
                    if sm_x is not None and sm_x not in raw_streams and doc.xref_is_stream(sm_x):
                        sm_raw = doc.xref_stream_raw(sm_x)
                        if sm_raw is not None and len(sm_raw) <= _MAX_SNAPSHOT_IMAGE_STREAM_BYTES:
                            extra_objs[sm_x] = doc.xref_object(sm_x)
                            raw_streams[sm_x] = sm_raw
            except Exception:
                _logger.debug("Image XObject yedeği alınamadı (xref=%s)", img_xref, exc_info=True)

        def _collect_owner_xobjects(owner_xref: int, depth: int = 0):
            if depth > 3 or owner_xref <= 0 or owner_xref in visited_owners:
                return
            visited_owners.add(owner_xref)
            try:
                r_k, r_v = doc.xref_get_key(owner_xref, "Resources")
                if r_k == "xref":
                    r_x = _parse_xref_ref(r_v)
                    if r_x is not None and r_x not in extra_objs:
                        extra_objs[r_x] = doc.xref_object(r_x)
                xo_k, xo_v = doc.xref_get_key(owner_xref, "Resources/XObject")
                xobj_dict_str = ""
                if xo_k == "dict":
                    xobj_dict_str = xo_v
                elif xo_k == "xref":
                    xo_x = _parse_xref_ref(xo_v)
                    if xo_x is not None:
                        if xo_x not in extra_objs:
                            extra_objs[xo_x] = doc.xref_object(xo_x)
                        xobj_dict_str = extra_objs[xo_x]
                if not xobj_dict_str:
                    return
                for m_x in _HISTORY_XREF_RE.finditer(xobj_dict_str):
                    xx = int(m_x.group(1))
                    if xx <= 0:
                        continue
                    sub_k, sub_v = doc.xref_get_key(xx, "Subtype")
                    if sub_v == "/Form" and doc.xref_is_stream(xx):
                        if xx not in streams:
                            extra_objs[xx] = doc.xref_object(xx)
                            streams[xx] = doc.xref_stream(xx)
                        _collect_owner_xobjects(xx, depth + 1)
                    elif sub_v == "/Image":
                        _backup_image_stream(xx)
            except Exception:
                _logger.debug("XObject ağacı yedeklenemedi (owner=%s)", owner_xref, exc_info=True)

        _collect_owner_xobjects(pxref, 0)

    annot_objs: dict[int, str] = {}
    annot_ap_streams: dict[int, tuple[str, bytes]] = {}
    page_annot_xrefs: set[int] = set()
    for a in pg.annots() or ():
        ax = a.xref
        page_annot_xrefs.add(ax)
        try:
            annot_objs[ax] = doc.xref_object(ax)
            ap_kind, ap_val = doc.xref_get_key(ax, "AP/N")
            if ap_kind == "xref":
                ap_x = _parse_xref_ref(ap_val)
                if ap_x is not None:
                    annot_ap_streams[ap_x] = (doc.xref_object(ap_x), doc.xref_stream(ap_x))
        except Exception:
            pass
    for w in pg.widgets() or ():
        wx = w.xref
        try:
            annot_objs[wx] = doc.xref_object(wx)
            p_cur = wx
            for _ in range(4):
                pk, pv = doc.xref_get_key(p_cur, "Parent")
                if pk != "xref":
                    break
                px = _parse_xref_ref(pv)
                if px is None or px in extra_objs:
                    break
                extra_objs[px] = doc.xref_object(px)
                p_cur = px
            ap_kind, ap_val = doc.xref_get_key(wx, "AP/N")
            if ap_kind == "xref":
                ap_x = _parse_xref_ref(ap_val)
                if ap_x is not None:
                    annot_ap_streams[ap_x] = (doc.xref_object(ap_x), doc.xref_stream(ap_x))
            elif ap_kind == "dict" and ap_val:
                for m_sub in _XREF_TOKEN_RE.finditer(ap_val):
                    sx = int(m_sub.group(1))
                    if sx not in annot_ap_streams and doc.xref_is_stream(sx):
                        annot_ap_streams[sx] = (doc.xref_object(sx), doc.xref_stream(sx))
        except Exception:
            pass
    del pg

    sticky_entries: dict[int, dict] = {}
    if sticky_cache:
        for xref, info in sticky_cache.items():
            if info.get("page_idx") == page_idx or xref in page_annot_xrefs:
                sticky_entries[xref] = dict(info)

    freetext_entries: dict[int, dict] = {}
    if freetext_meta:
        for xref, info in freetext_meta.items():
            if xref in page_annot_xrefs:
                freetext_entries[xref] = dict(info)

    approx = (
        len(page_obj)
        + sum(len(v) for v in extra_objs.values())
        + sum(len(v) for v in streams.values())
        + sum(len(v) for v in raw_streams.values())
        + sum(len(v) for v in annot_objs.values())
        + sum(len(v[0]) + len(v[1]) for v in annot_ap_streams.values())
    )
    return PageSnapshot(
        page_idx=page_idx,
        pxref=pxref,
        page_obj=page_obj,
        extra_objs=extra_objs,
        streams=streams,
        annot_objs=annot_objs,
        annot_ap_streams=annot_ap_streams,
        sticky_entries=sticky_entries,
        freetext_entries=freetext_entries,
        rotation=rotation,
        approx_bytes=approx,
        raw_streams=raw_streams,
    )


def restore_page_snapshot(
    doc: pymupdf.Document,
    snap: PageSnapshot,
    sticky_cache: dict[int, dict] | None = None,
    freetext_meta: dict[int, dict] | None = None,
) -> int:
    """Yakalanmış sayfa anlık görüntüsünü xref kimliğini koruyarak belgeye geri yükler."""
    for ox, obj_str in snap.extra_objs.items():
        try:
            doc.update_object(ox, obj_str)
        except Exception:
            _logger.warning("History restore: extra_obj güncellenemedi (xref=%s)", ox, exc_info=True)

    for ax, obj_str in snap.annot_objs.items():
        try:
            doc.update_object(ax, obj_str)
        except Exception:
            _logger.warning("History restore: annot_obj güncellenemedi (xref=%s)", ax, exc_info=True)

    for ap_x, (ap_obj, ap_bytes) in snap.annot_ap_streams.items():
        try:
            doc.update_object(ap_x, ap_obj)
            doc.update_stream(ap_x, ap_bytes, compress=True)
        except Exception:
            _logger.warning("History restore: AP stream güncellenemedi (xref=%s)", ap_x, exc_info=True)

    for cx, decoded in snap.streams.items():
        try:
            doc.update_stream(cx, decoded, compress=True)
        except Exception:
            _logger.warning("History restore: content stream güncellenemedi (xref=%s)", cx, exc_info=True)

    for rx_s, raw_bytes in snap.raw_streams.items():
        try:
            # Önce ham akışı yaz, ardından /Filter (/DCTDecode vb.) sözlüğünü geri yükle ve MuPDF görüntü önbelleğini boşalt
            doc.update_stream(rx_s, raw_bytes, compress=False)
            if rx_s in snap.extra_objs:
                doc.update_object(rx_s, snap.extra_objs[rx_s])
        except Exception:
            _logger.warning("History restore: raw image stream güncellenemedi (xref=%s)", rx_s, exc_info=True)
    if snap.raw_streams:
        try:
            pymupdf.TOOLS.store_shrink(100)
        except Exception:
            pass

    doc.update_object(snap.pxref, snap.page_obj)
    pg_reload = doc[snap.page_idx]
    try:
        doc.reload_page(pg_reload)
    except AssertionError:
        pass
    finally:
        del pg_reload

    if sticky_cache is not None:
        stale_s = [k for k, v in sticky_cache.items() if v.get("page_idx") == snap.page_idx]
        for k in stale_s:
            sticky_cache.pop(k, None)
        for k, v in snap.sticky_entries.items():
            sticky_cache[k] = dict(v)

    if freetext_meta is not None:
        pg = doc[snap.page_idx]
        alive_xrefs = {a.xref for a in (pg.annots() or ())}
        del pg
        for k in list(freetext_meta.keys()):
            if k in snap.annot_objs and k not in alive_xrefs:
                freetext_meta.pop(k, None)
        for k, v in snap.freetext_entries.items():
            freetext_meta[k] = dict(v)

    return snap.page_idx


class DocumentCommandHistory:
    """Bellek bütçeli, sekme bazlı birleşik Geri Al / Yinele (Undo / Redo) komut yığını."""

    def __init__(self, max_steps: int = 45, max_bytes: int = 24 * 1024 * 1024):
        self.max_steps = max(5, int(max_steps))
        self.max_bytes = max(2 * 1024 * 1024, int(max_bytes))
        self._undo_stack: list[HistoryEntry] = []
        self._redo_stack: list[HistoryEntry] = []
        self._total_bytes: int = 0

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    @property
    def undo_label(self) -> str:
        return self._undo_stack[-1].label if self._undo_stack else ""

    @property
    def redo_label(self) -> str:
        return self._redo_stack[-1].label if self._redo_stack else ""

    def clear(self):
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._total_bytes = 0

    def _recalc_bytes(self):
        self._total_bytes = sum(e.approx_bytes for e in self._undo_stack) + sum(
            e.approx_bytes for e in self._redo_stack
        )

    def _enforce_limits(self):
        while len(self._undo_stack) > self.max_steps:
            ev = self._undo_stack.pop(0)
            self._total_bytes = max(0, self._total_bytes - ev.approx_bytes)
        while len(self._undo_stack) > 1 and self._total_bytes > self.max_bytes:
            ev = self._undo_stack.pop(0)
            self._total_bytes = max(0, self._total_bytes - ev.approx_bytes)

    def record(
        self,
        label: str,
        before: list[PageSnapshot],
        after: list[PageSnapshot],
        *,
        clear_text: bool = False,
        layout_changed: bool = False,
        catalog_acro_before: tuple[str, str | None] | None = None,
        catalog_acro_after: tuple[str, str | None] | None = None,
    ):
        if not before or not after:
            return
        entry_bytes = sum(s.approx_bytes for s in before) + sum(s.approx_bytes for s in after)
        entry = HistoryEntry(
            label=label,
            before=before,
            after=after,
            clear_text=clear_text,
            layout_changed=layout_changed,
            approx_bytes=entry_bytes,
            catalog_acro_before=catalog_acro_before,
            catalog_acro_after=catalog_acro_after,
        )
        self._undo_stack.append(entry)
        self._redo_stack.clear()
        self._recalc_bytes()
        self._enforce_limits()

    @staticmethod
    def _restore_catalog_acro(doc: pymupdf.Document, state: tuple[str, str | None] | None):
        if state is None:
            return
        acro_val, acro_obj = state
        try:
            cat_x = doc.pdf_catalog()
            if acro_obj is not None:
                ax = _parse_xref_ref(acro_val)
                if ax is not None:
                    doc.update_object(ax, acro_obj)
            if acro_val:
                doc.xref_set_key(cat_x, "AcroForm", acro_val)
            else:
                doc.xref_set_key(cat_x, "AcroForm", "null")
        except Exception:
            pass

    def undo(
        self,
        doc: pymupdf.Document,
        sticky_cache: dict[int, dict] | None = None,
        freetext_meta: dict[int, dict] | None = None,
    ) -> HistoryApplyResult | None:
        if not self._undo_stack:
            return None
        entry = self._undo_stack.pop()
        pages: list[int] = []
        try:
            self._restore_catalog_acro(doc, entry.catalog_acro_before)
            for snap in entry.before:
                if 0 <= snap.page_idx < doc.page_count:
                    restore_page_snapshot(doc, snap, sticky_cache, freetext_meta)
                    pages.append(snap.page_idx)
        except Exception:
            self._undo_stack.append(entry)
            raise
        self._redo_stack.append(entry)
        return HistoryApplyResult(
            label=entry.label,
            page_indices=pages,
            clear_text=entry.clear_text,
            layout_changed=entry.layout_changed,
        )

    def redo(
        self,
        doc: pymupdf.Document,
        sticky_cache: dict[int, dict] | None = None,
        freetext_meta: dict[int, dict] | None = None,
    ) -> HistoryApplyResult | None:
        if not self._redo_stack:
            return None
        entry = self._redo_stack.pop()
        pages: list[int] = []
        try:
            self._restore_catalog_acro(doc, entry.catalog_acro_after)
            for snap in entry.after:
                if 0 <= snap.page_idx < doc.page_count:
                    restore_page_snapshot(doc, snap, sticky_cache, freetext_meta)
                    pages.append(snap.page_idx)
        except Exception:
            self._redo_stack.append(entry)
            raise
        self._undo_stack.append(entry)
        return HistoryApplyResult(
            label=entry.label,
            page_indices=pages,
            clear_text=entry.clear_text,
            layout_changed=entry.layout_changed,
        )


def capture_catalog_acro_state(doc: pymupdf.Document) -> tuple[str, str | None]:
    """Katalogdaki /AcroForm referansını ve dolaylı sözlük metnini yakalar (Flatten Undo için)."""
    try:
        kind, val = doc.xref_get_key(doc.pdf_catalog(), "AcroForm")
        if kind == "null" or not val:
            return ("", None)
        obj_str = None
        if kind == "xref":
            ax = _parse_xref_ref(val)
            if ax is not None:
                obj_str = doc.xref_object(ax)
        return (val, obj_str)
    except Exception:
        return ("", None)
