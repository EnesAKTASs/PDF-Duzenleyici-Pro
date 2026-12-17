"""PDF Düzenleyici Pro — Ana uygulama giriş noktası ve uzaktan güncelleme yükleyicisi."""

import importlib.abc
import importlib.util
import json
import os
import shutil
import sys

# Bu sabitler PyInstaller ile EXE derlendiği andaki gömülü çekirdek sürümü temsil eder.
_BUILTIN_VERSION = "3.4.0"
_BUILTIN_RUNTIME = "2.2.0"

os.environ["PDFPRO_BUILTIN_VERSION"] = _BUILTIN_VERSION
os.environ["PDFPRO_BUILTIN_RUNTIME"] = _BUILTIN_RUNTIME


def _ver_tuple(ver_str: str) -> tuple[int, ...]:
    cleaned = (ver_str or "").strip().lstrip("vV").split("-", 1)[0].split("+", 1)[0]
    if not cleaned:
        return (0, 0, 0)
    nums = []
    for piece in cleaned.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


class _OverlayPackageFinder(importlib.abc.MetaPathFinder):
    """PyInstaller PYZ arşivinden ÖNCE uzaktan indirilen güncel pdf_editor modüllerini yükler."""

    def __init__(self, root_dir: str, pkg_prefix: str = "pdf_editor"):
        self.root_dir = root_dir
        self.pkg_prefix = pkg_prefix

    def find_spec(self, fullname: str, path=None, target=None):
        if fullname != self.pkg_prefix and not fullname.startswith(self.pkg_prefix + "."):
            return None
        parts = fullname.split(".")
        pkg_init = os.path.join(self.root_dir, *parts, "__init__.py")
        if os.path.isfile(pkg_init):
            return importlib.util.spec_from_file_location(
                fullname,
                pkg_init,
                submodule_search_locations=[os.path.dirname(pkg_init)],
            )
        mod_py = os.path.join(self.root_dir, *parts) + ".py"
        if os.path.isfile(mod_py):
            return importlib.util.spec_from_file_location(fullname, mod_py)
        return None


def _try_activate_remote_overlay() -> _OverlayPackageFinder | None:
    """Kurulu EXE modunda geçerli bir uzaktan güncelleme katmanı varsa devreye alır."""
    is_frozen = bool(getattr(sys, "frozen", False))
    allow_src = os.environ.get("PDFPRO_ALLOW_SOURCE_OVERLAY", "").strip() == "1"
    if not is_frozen and not allow_src:
        return None

    update_root = os.environ.get("PDFPRO_UPDATE_ROOT", "").strip()
    if not update_root:
        local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        update_root = os.path.join(local_app, "PDFDuzenleyiciPro")

    overlay_dir = os.path.join(update_root, "app_update")
    meta_path = os.path.join(overlay_dir, "overlay_meta.json")
    init_py = os.path.join(overlay_dir, "pdf_editor", "__init__.py")
    if not os.path.isfile(meta_path) or not os.path.isfile(init_py):
        return None

    try:
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        ov_ver = str(meta.get("version") or "")
        min_rt = str(meta.get("min_runtime_version") or "0.0.0")
        if _ver_tuple(ov_ver) <= _ver_tuple(_BUILTIN_VERSION):
            # Kullanıcı daha yeni bir tam kurulum EXE'si kurmuş; eski katmanı temizle
            shutil.rmtree(overlay_dir, ignore_errors=True)
            return None
        if _ver_tuple(min_rt) > _ver_tuple(_BUILTIN_RUNTIME):
            return None
    except Exception:
        return None

    update_root = os.path.dirname(overlay_dir)
    boot_state_path = os.path.join(update_root, "overlay_boot_state.json")
    pending_boots = 0
    try:
        if os.path.isfile(boot_state_path):
            with open(boot_state_path, "r", encoding="utf-8") as bf:
                st = json.load(bf)
            if isinstance(st, dict) and str(st.get("version") or "") == ov_ver:
                if not bool(st.get("healthy", False)):
                    pending_boots = int(st.get("pending_boots", 0) or 0)
    except Exception:
        pending_boots = 0

    if pending_boots >= 3:
        import shutil as _shutil

        rollback_dir = os.path.join(update_root, "app_update_rollback")
        _shutil.rmtree(rollback_dir, ignore_errors=True)
        try:
            os.replace(overlay_dir, rollback_dir)
        except Exception:
            _shutil.rmtree(overlay_dir, ignore_errors=True)
        try:
            if os.path.isfile(boot_state_path):
                os.remove(boot_state_path)
        except Exception:
            pass
        try:
            with open(os.path.join(update_root, "overlay_error.log"), "a", encoding="utf-8") as lf:
                lf.write(f"[BOOT-GUARD] v{ov_ver} art arda {pending_boots} kez açılışı tamamlayamadığı için gömülü sürüme geri alındı.\n")
        except Exception:
            pass
        return None

    try:
        tmp_st = f"{boot_state_path}.tmp.{os.getpid()}"
        with open(tmp_st, "w", encoding="utf-8") as bf:
            json.dump({"version": ov_ver, "pending_boots": pending_boots + 1, "healthy": False}, bf)
        os.replace(tmp_st, boot_state_path)
    except Exception:
        pass

    finder = _OverlayPackageFinder(overlay_dir)
    sys.meta_path.insert(0, finder)
    os.environ["PDFPRO_OVERLAY_DIR"] = overlay_dir
    return finder


_ACTIVE_FINDER = _try_activate_remote_overlay()

try:
    from pdf_editor.config.theme import STICKY_THEMES
    from pdf_editor.core.pdf_helpers import find_closest_sticky_theme, strip_html_tags
    from pdf_editor.ui.icons import create_modern_icons
    from pdf_editor.ui.reader_app import SumatraPDFReaderApp
    from pdf_editor.ui.widgets import ModernTooltip
except Exception:
    # Güvenli geri dönüş (Rollback): Bozuk bir katman asla uygulamayı açılmaz hale getiremez!
    if _ACTIVE_FINDER is not None:
        if _ACTIVE_FINDER in sys.meta_path:
            sys.meta_path.remove(_ACTIVE_FINDER)
        bad_dir = os.environ.pop("PDFPRO_OVERLAY_DIR", "")
        if bad_dir and os.path.isdir(bad_dir):
            try:
                import traceback
                log_p = os.path.join(os.path.dirname(bad_dir), "overlay_rollback.log")
                with open(log_p, "w", encoding="utf-8") as lf:
                    lf.write(traceback.format_exc())
            except Exception:
                pass
        for mod_name in [m for m in list(sys.modules) if m == "pdf_editor" or m.startswith("pdf_editor.")]:
            sys.modules.pop(mod_name, None)
        if bad_dir and os.path.isdir(bad_dir):
            shutil.rmtree(bad_dir + "_rollback", ignore_errors=True)
            try:
                os.replace(bad_dir, bad_dir + "_rollback")
            except Exception:
                shutil.rmtree(bad_dir, ignore_errors=True)
        from pdf_editor.config.theme import STICKY_THEMES
        from pdf_editor.core.pdf_helpers import find_closest_sticky_theme, strip_html_tags
        from pdf_editor.ui.icons import create_modern_icons
        from pdf_editor.ui.reader_app import SumatraPDFReaderApp
        from pdf_editor.ui.widgets import ModernTooltip
    else:
        raise

__all__ = [
    "ModernTooltip",
    "STICKY_THEMES",
    "SumatraPDFReaderApp",
    "create_modern_icons",
    "find_closest_sticky_theme",
    "parse_cli_pdf_arg",
    "strip_html_tags",
]


def parse_cli_pdf_arg(argv: list[str] | None = None) -> str | None:
    """Komut satırı veya 'Birlikte Aç' argümanından geçerli PDF dosya yolunu çözer."""
    args = sys.argv[1:] if argv is None else argv
    for arg in args:
        if not arg or arg.startswith("-"):
            continue
        cleaned = arg.strip().strip('"')
        if cleaned and os.path.isfile(cleaned):
            return os.path.abspath(cleaned)
    return None


if __name__ == "__main__":
    cli_pdf = parse_cli_pdf_arg()
    allow_multi = os.environ.get("PDFPRO_ALLOW_MULTI_INSTANCE", "").strip() == "1"
    if not allow_multi:
        try:
            from pdf_editor.core.single_instance import try_notify_existing_instance

            if try_notify_existing_instance(cli_pdf):
                sys.exit(0)
        except Exception:
            pass
    app = SumatraPDFReaderApp(
        initial_pdf=cli_pdf,
        enable_single_instance=not allow_multi,
        restore_session=(cli_pdf is None),
    )
    app.mainloop()
