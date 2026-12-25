"""Belge okuma oturumu (kaldığı sayfa, zoom, görünüm, tema) ve Son Açılan Dosyalar yöneticisi."""

from __future__ import annotations

import json
import os
import tempfile
import time
from typing import Any

DEFAULT_STATE_DIR = os.path.join(os.path.expanduser("~"), ".pdf_reader_pro")
DEFAULT_STATE_PATH = os.path.join(DEFAULT_STATE_DIR, "reader_state.json")


def _norm_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _is_temp_path(path: str) -> bool:
    try:
        abs_p = _norm_key(path)
        tmp_root = _norm_key(tempfile.gettempdir())
        return abs_p.startswith(tmp_root)
    except Exception:
        return False


class ReadingSessionManager:
    """
    Her PDF belgesi için son okunan sayfa, görünüm modu, yakınlaştırma, okuma teması ve
    kaydırma konumunu atomik olarak saklar; ayrıca 'Son Açılan Dosyalar' listesini yönetir.
    """

    def __init__(self, state_path: str | None = None, max_entries: int = 80):
        self.state_path = state_path or DEFAULT_STATE_PATH
        self.max_entries = max(10, int(max_entries))

    def _read_all(self) -> dict[str, dict[str, Any]]:
        if not os.path.isfile(self.state_path):
            return {}
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                return {k: v for k, v in loaded.items() if isinstance(v, dict)}
        except Exception:
            return {}
        return {}

    def _write_all(self, data: dict[str, dict[str, Any]]):
        parent = os.path.dirname(os.path.abspath(self.state_path))
        os.makedirs(parent, exist_ok=True)
        if len(data) > self.max_entries:
            oldest = sorted(data.items(), key=lambda kv: float(kv[1].get("ts", 0.0)))[: -self.max_entries]
            for k, _ in oldest:
                data.pop(k, None)
        fd, tmp_s = tempfile.mkstemp(prefix=".rstate_", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp_s, self.state_path)
        except Exception:
            try:
                if os.path.exists(tmp_s):
                    os.remove(tmp_s)
            except Exception:
                pass

    def load_doc_state(self, path: str, *, allow_temp: bool = False) -> dict[str, Any] | None:
        if not path:
            return None
        if not allow_temp and _is_temp_path(path):
            return None
        key = _norm_key(path)
        data = self._read_all()
        entry = data.get(key)
        return dict(entry) if isinstance(entry, dict) else None

    def save_doc_state(
        self,
        path: str,
        *,
        page: int,
        view_mode: str,
        zoom_level: float,
        fit_mode: str | None,
        reading_theme: str = "normal",
        scroll_frac_y: float = 0.0,
        total_pages: int = 0,
        allow_temp: bool = False,
    ):
        if not path:
            return
        if not allow_temp and _is_temp_path(path):
            return
        abs_orig = os.path.abspath(path)
        key = _norm_key(abs_orig)
        data = self._read_all()
        data[key] = {
            "path": abs_orig,
            "name": os.path.basename(abs_orig),
            "page": max(0, int(page)),
            "total_pages": max(0, int(total_pages)),
            "view_mode": view_mode if view_mode in ("single", "double", "continuous") else "continuous",
            "zoom_level": float(zoom_level),
            "fit_mode": fit_mode if fit_mode in ("page", "width", None) else "width",
            "reading_theme": reading_theme if reading_theme in ("normal", "sepia", "dark") else "normal",
            "scroll_frac_y": max(0.0, min(1.0, float(scroll_frac_y))),
            "ts": time.time(),
        }
        self._write_all(data)

    def save_many(self, items: list[dict[str, Any]], *, allow_temp: bool = False):
        """Birden fazla açık sekmenin durumunu tek disk yazımında atomik olarak kaydeder."""
        if not items:
            return
        data = self._read_all()
        changed = False
        now = time.time()
        for idx, it in enumerate(items):
            path = str(it.get("path") or "")
            if not path or (not allow_temp and _is_temp_path(path)):
                continue
            abs_orig = os.path.abspath(path)
            key = _norm_key(abs_orig)
            data[key] = {
                "path": abs_orig,
                "name": os.path.basename(abs_orig),
                "page": max(0, int(it.get("page", 0))),
                "total_pages": max(0, int(it.get("total_pages", 0))),
                "view_mode": it.get("view_mode") if it.get("view_mode") in ("single", "double", "continuous") else "continuous",
                "zoom_level": float(it.get("zoom_level", 1.0)),
                "fit_mode": it.get("fit_mode") if it.get("fit_mode") in ("page", "width", None) else "width",
                "reading_theme": it.get("reading_theme") if it.get("reading_theme") in ("normal", "sepia", "dark") else "normal",
                "scroll_frac_y": max(0.0, min(1.0, float(it.get("scroll_frac_y", 0.0)))),
                "ts": float(it.get("ts", now + idx * 0.001)),
            }
            changed = True
        if changed:
            self._write_all(data)

    def list_recent_files(self, limit: int = 10, *, existing_only: bool = True) -> list[dict[str, Any]]:
        """En son açılan PDF dosyalarını en yeniden eskiye sıralı döndürür."""
        data = self._read_all()
        entries: list[dict[str, Any]] = []
        for norm_k, info in data.items():
            raw_path = str(info.get("path") or norm_k)
            if not raw_path:
                continue
            if existing_only and not os.path.isfile(raw_path):
                continue
            item = dict(info)
            item["path"] = raw_path
            item["name"] = str(info.get("name") or os.path.basename(raw_path))
            entries.append(item)
        entries.sort(key=lambda e: float(e.get("ts", 0.0)), reverse=True)
        return entries[: max(1, int(limit))]

    def remove_recent_file(self, path: str):
        if not path:
            return
        data = self._read_all()
        if data.pop(_norm_key(path), None) is not None:
            self._write_all(data)

    def clear_recent_files(self):
        self._write_all({})

    @property
    def workspace_path(self) -> str:
        return os.path.join(os.path.dirname(os.path.abspath(self.state_path)), "workspace_session.json")

    def save_workspace_session(
        self,
        open_tabs: list[dict[str, Any]],
        *,
        active_path: str = "",
        app_theme: str = "cream",
        window_geometry: str = "",
        toolbar_mode: str = "standard",
        ribbon_pinned: bool = True,
        allow_temp: bool = False,
    ):
        """Açık sekme listesini, aktif sekmeyi, pencere temasını, şerit modunu ve boyutunu atomik kaydeder."""
        clean_tabs: list[dict[str, Any]] = []
        seen: set[str] = set()
        for t in open_tabs:
            p = str(t.get("path") or "")
            if not p or (not allow_temp and _is_temp_path(p)):
                continue
            abs_p = os.path.abspath(p)
            nk = _norm_key(abs_p)
            if nk in seen:
                continue
            seen.add(nk)
            clean_tabs.append({"path": abs_p, "page": max(0, int(t.get("page", 0)))})

        payload = {
            "tabs": clean_tabs,
            "active_path": os.path.abspath(active_path) if active_path else "",
            "app_theme": app_theme if app_theme in ("cream", "white", "dark") else "cream",
            "window_geometry": str(window_geometry or ""),
            "toolbar_mode": toolbar_mode if toolbar_mode in ("standard", "compact") else "standard",
            "ribbon_pinned": bool(ribbon_pinned),
            "ts": time.time(),
        }
        parent = os.path.dirname(os.path.abspath(self.workspace_path))
        os.makedirs(parent, exist_ok=True)
        fd, tmp_w = tempfile.mkstemp(prefix=".ws_", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=1)
            os.replace(tmp_w, self.workspace_path)
        except Exception:
            try:
                if os.path.exists(tmp_w):
                    os.remove(tmp_w)
            except Exception:
                pass

    def load_workspace_session(self, *, existing_only: bool = True) -> dict[str, Any]:
        """Önceki kapanışta açık kalan PDF sekmelerini ve arayüz tercihlerini yükler."""
        empty: dict[str, Any] = {
            "tabs": [],
            "active_path": "",
            "app_theme": "cream",
            "window_geometry": "",
            "toolbar_mode": "standard",
            "ribbon_pinned": True,
        }
        if not os.path.isfile(self.workspace_path):
            return empty
        try:
            with open(self.workspace_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                return empty
            tabs_out: list[dict[str, Any]] = []
            for t in raw.get("tabs") or []:
                if not isinstance(t, dict):
                    continue
                p = str(t.get("path") or "")
                if not p:
                    continue
                if existing_only and not os.path.isfile(p):
                    continue
                tabs_out.append({"path": p, "page": max(0, int(t.get("page", 0)))})
            th = str(raw.get("app_theme") or "cream")
            tm = str(raw.get("toolbar_mode") or "standard")
            rp = raw.get("ribbon_pinned", True)
            return {
                "tabs": tabs_out,
                "active_path": str(raw.get("active_path") or ""),
                "app_theme": th if th in ("cream", "white", "dark") else "cream",
                "window_geometry": str(raw.get("window_geometry") or ""),
                "toolbar_mode": tm if tm in ("standard", "compact") else "standard",
                "ribbon_pinned": bool(rp) if isinstance(rp, bool) else True,
            }
        except Exception:
            return empty
