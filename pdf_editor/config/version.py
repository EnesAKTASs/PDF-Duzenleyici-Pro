"""Uygulama sürüm sabitleri ve semantik sürüm karşılaştırma yardımcıları."""

import os

# Bu sürüm her uzaktan kod güncellemesinde (guncelleme_yayinla.py ile) artırılır.
APP_VERSION = "3.5.0"

# PyInstaller ikili (binary/DLL) çalışma zamanı taban sürümü.
# Yalnızca yeni bir C/Python kütüphanesi eklendiğinde artırılır; aynı kaldığı sürece
# yeni özellikler ~250 KB'lık hızlı kod paketiyle 1-2 saniyede EXE derlemeden güncellenir.
RUNTIME_VERSION = "2.2.0"

# Gömülü EXE çekirdek sürümü (main.py açılışta ortam değişkenine yazar)
BUILTIN_EXE_VERSION = os.environ.get("PDFPRO_BUILTIN_VERSION", APP_VERSION)
BUILTIN_RUNTIME_VERSION = os.environ.get("PDFPRO_BUILTIN_RUNTIME", RUNTIME_VERSION)


def parse_version_tuple(ver_str: str) -> tuple[int, ...]:
    """'v2.2.1' veya '2.2.1-beta' gibi sürüm dizgelerini karşılaştırılabilir tam sayı demetine çevirir."""
    cleaned = (ver_str or "").strip().lstrip("vV")
    if not cleaned:
        return (0, 0, 0)
    main_part = cleaned.split("-", 1)[0].split("+", 1)[0]
    nums: list[int] = []
    for piece in main_part.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def is_newer_version(candidate: str, current: str) -> bool:
    """candidate sürümü current sürümünden büyükse True döndürür."""
    return parse_version_tuple(candidate) > parse_version_tuple(current)


def is_runtime_compatible(min_runtime: str, local_runtime: str | None = None) -> bool:
    """Uzaktan güncelleme paketinin mevcut kurulu EXE çalışma zamanıyla uyumlu olup olmadığını denetler."""
    if not (min_runtime or "").strip():
        return True
    base = local_runtime or BUILTIN_RUNTIME_VERSION
    return parse_version_tuple(min_runtime) <= parse_version_tuple(base)


def get_app_update_root() -> str:
    """Kullanıcı yetkisiyle yazılabilen kalıcı uzaktan güncelleme dizinini döndürür."""
    override = os.environ.get("PDFPRO_UPDATE_ROOT", "").strip()
    if override:
        return override
    local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(local_app, "PDFDuzenleyiciPro")


def get_active_overlay_dir() -> str | None:
    """Şu anda aktif bir uzaktan güncelleme katmanı çalışıyorsa dizin yolunu döndürür."""
    val = os.environ.get("PDFPRO_OVERLAY_DIR", "").strip()
    return val if val and os.path.isdir(val) else None
