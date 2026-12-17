"""Uzaktan Güncelleme Servisi (GitHub / Manifest URL + ~250 KB Hızlı Katman ve Tam Kurulum EXE Desteği)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from pdf_editor.config.theme import get_resource_path
from pdf_editor.config.version import (
    APP_VERSION,
    BUILTIN_EXE_VERSION,
    BUILTIN_RUNTIME_VERSION,
    RUNTIME_VERSION,
    get_active_overlay_dir,
    get_app_update_root,
    is_newer_version,
    is_runtime_compatible,
    parse_version_tuple,
)
from pdf_editor.services.translator import DEFAULT_CONFIG_DIR

UPDATER_USER_AGENT = f"PDFDuzenleyiciPro-Updater/{APP_VERSION}"
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
MAX_PATCH_DOWNLOAD_BYTES = 80 * 1024 * 1024
MAX_INSTALLER_DOWNLOAD_BYTES = 250 * 1024 * 1024
MAX_PATCH_UNZIP_BYTES = 200 * 1024 * 1024
MAX_PATCH_FILES = 2500


def _is_valid_sha256_hex(val: str) -> bool:
    return bool(_SHA256_HEX_RE.match((val or "").strip()))


def _ps_single_quote(val: str) -> str:
    """PowerShell tek tırnaklı string sabiti için güvenli kaçış uygular."""
    return str(val or "").replace("'", "''")


def _resolve_powershell_exe() -> str:
    """Sabit Windows sistem PowerShell yürütülebilir yolunu döndürür."""
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    cand = os.path.join(sys_root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    if os.path.isfile(cand):
        return cand
    return "powershell.exe"


def _clear_overlay_boot_state(update_root: str | None = None) -> None:
    root = update_root or get_app_update_root()
    st_path = os.path.join(root, "overlay_boot_state.json")
    try:
        if os.path.isfile(st_path):
            os.remove(st_path)
    except Exception:
        pass


def mark_overlay_boot_healthy() -> None:
    """Aktif uzaktan güncelleme katmanının açılışı sorunsuz tamamladığını işaretler."""
    if not get_active_overlay_dir():
        return
    st_path = os.path.join(get_app_update_root(), "overlay_boot_state.json")
    if not os.path.isfile(st_path):
        return
    try:
        with open(st_path, "r", encoding="utf-8") as f:
            st = json.load(f)
        if not isinstance(st, dict):
            return
        if bool(st.get("healthy", False)) and int(st.get("pending_boots", 0) or 0) == 0:
            return
        st["pending_boots"] = 0
        st["healthy"] = True
        tmp = f"{st_path}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f)
        os.replace(tmp, st_path)
    except Exception:
        pass


@dataclass
class UpdateCheckResult:
    """Uzaktan güncelleme denetimi sonucu."""

    has_update: bool
    current_version: str
    remote_version: str
    delivery_kind: str = "none"  # 'patch_zip' | 'installer_exe' | 'none'
    download_url: str = ""
    sha256: str = ""
    size_bytes: int = 0
    release_notes: str = ""
    published_at: str = ""
    min_runtime_version: str = "2.2.0"
    source_label: str = ""
    status_message: str = ""
    release_history: list[dict] = field(default_factory=list)


def normalize_changelog_entries(raw_entries) -> list[dict]:
    """Sürüm günlüğü kayıtlarını geçerli, sürüm sırasına dizilmiş standart sözlük listesine dönüştürür."""
    if not isinstance(raw_entries, list):
        return []
    out: list[dict] = []
    for item in raw_entries:
        if not isinstance(item, dict):
            continue
        ver = str(item.get("version") or "").strip().lstrip("vV")
        if not ver:
            continue
        raw_hl = item.get("highlights") or item.get("changes") or []
        if isinstance(raw_hl, str):
            highlights = [s.strip("•- \t") for s in raw_hl.splitlines() if s.strip()]
        elif isinstance(raw_hl, list):
            highlights = [str(x).strip() for x in raw_hl if str(x).strip()]
        else:
            highlights = []
        notes_fallback = str(item.get("notes") or "").strip()
        if not highlights and notes_fallback:
            highlights = [s.strip() for s in re.split(r"\s*;\s*|\n+", notes_fallback) if s.strip()]
        out.append({
            "version": ver,
            "date": str(item.get("date") or "").strip(),
            "title": str(item.get("title") or f"v{ver} Güncellemesi").strip(),
            "highlights": highlights,
        })
    out.sort(key=lambda e: parse_version_tuple(e["version"]), reverse=True)
    return out


def load_local_changelog(changelog_path: str | None = None) -> list[dict]:
    """Paket içindeki changelog.json dosyasından yerleşik sürüm geçmişini yükler."""
    cand = changelog_path or get_resource_path(os.path.join("pdf_editor", "config", "changelog.json"))
    if not cand or not os.path.isfile(cand):
        return []
    try:
        with open(cand, "r", encoding="utf-8-sig") as f:
            return normalize_changelog_entries(json.load(f))
    except Exception:
        return []


def merge_release_histories(
    remote_history: list[dict] | None = None,
    local_history: list[dict] | None = None,
    remote_version: str = "",
    remote_notes: str = "",
    remote_date: str = "",
) -> list[dict]:
    """Uzak manifest ve yerel sürüm geçmişini çakışmasız tek kronolojik listede birleştirir."""
    by_key: dict[tuple[int, ...], dict] = {}
    for entry in normalize_changelog_entries(local_history or []):
        k = parse_version_tuple(entry["version"])
        by_key[k] = entry

    for entry in normalize_changelog_entries(remote_history or []):
        k = parse_version_tuple(entry["version"])
        existing = by_key.get(k)
        if existing is None or len(entry.get("highlights", [])) >= len(existing.get("highlights", [])):
            by_key[k] = entry

    rem_clean = (remote_version or "").strip().lstrip("vV")
    if rem_clean:
        rk = parse_version_tuple(rem_clean)
        if rk not in by_key:
            hl = [s.strip() for s in re.split(r"\s*;\s*|\n+", remote_notes or "") if s.strip()]
            by_key[rk] = {
                "version": rem_clean,
                "date": (remote_date or "").strip()[:10],
                "title": f"v{rem_clean} Güncellemesi",
                "highlights": hl or ["Yeni geliştirmeler ve iyileştirmeler."],
            }

    merged = list(by_key.values())
    merged.sort(key=lambda e: parse_version_tuple(e["version"]), reverse=True)
    return merged


def format_release_history_text(
    entries: list[dict],
    current_version: str = APP_VERSION,
    remote_version: str = "",
) -> str:
    """Uygulama içi Sürüm Geçmişi metin kutusu için okunaklı özet üretir."""
    if not entries:
        return "Henüz kayıtlı sürüm geçmişi bulunamadı."
    cur_t = parse_version_tuple(current_version)
    rem_t = parse_version_tuple(remote_version) if (remote_version or "").strip() else ()
    blocks: list[str] = []
    for entry in entries:
        ver = entry["version"]
        vt = parse_version_tuple(ver)
        badges: list[str] = []
        if vt == cur_t:
            badges.append("Kurulu Sürüm")
        if rem_t and vt == rem_t and rem_t > cur_t:
            badges.append("Yeni Sürüm")
        badge_txt = f"  [{', '.join(badges)}]" if badges else ""
        date_txt = f" ({entry['date']})" if entry.get("date") else ""
        title_txt = f" — {entry['title']}" if entry.get("title") else ""
        header = f"v{ver}{title_txt}{date_txt}{badge_txt}"
        lines = [header]
        for hl in entry.get("highlights") or []:
            lines.append(f"  • {hl}")
        blocks.append("\n".join(lines))
    return ("\n" + ("─" * 52) + "\n").join(blocks)


def render_changelog_markdown(entries: list[dict]) -> str:
    """GitHub deposu için CHANGELOG.md içeriğini üretir."""
    lines = [
        "# Sürüm Geçmişi (Changelog)",
        "",
        "**PDF Düzenleyici Pro** için tüm sürümlerde yapılan yenilikler ve iyileştirmeler aşağıda listelenmiştir.",
        "Uygulama içinden **Güncelle** butonuna basarak bu yenilikleri tek tıkla indirebilirsiniz.",
        "",
    ]
    for entry in normalize_changelog_entries(entries):
        ver = entry["version"]
        date_str = entry.get("date") or ""
        title_str = entry.get("title") or ""
        heading = f"## v{ver}"
        if title_str:
            heading += f" — {title_str}"
        if date_str:
            heading += f" ({date_str})"
        lines.append(heading)
        lines.append("")
        for hl in entry.get("highlights") or []:
            lines.append(f"- {hl}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def upsert_changelog_entry(
    changelog_path: str,
    version: str,
    notes: str = "",
    title: str = "",
    date_str: str = "",
) -> list[dict]:
    """changelog.json içinde belirtilen sürüm yoksa ekler ve güncel sürüm listesini döndürür."""
    ver = (version or "").strip().lstrip("vV")
    existing = load_local_changelog(changelog_path)
    if not ver:
        return existing

    target_t = parse_version_tuple(ver)
    already = any(parse_version_tuple(e["version"]) == target_t for e in existing)
    if not already:
        clean_notes = (notes or "").strip()
        highlights = [s.strip() for s in re.split(r"\s*;\s*|\n+", clean_notes) if s.strip()]
        if not highlights:
            highlights = [f"v{ver} sürümü iyileştirmeleri ve hata düzeltmeleri."]
        new_entry = {
            "version": ver,
            "date": date_str or datetime.now().strftime("%Y-%m-%d"),
            "title": (title or "").strip() or f"v{ver} Güncellemesi",
            "highlights": highlights,
        }
        existing.insert(0, new_entry)
        existing.sort(key=lambda e: parse_version_tuple(e["version"]), reverse=True)
        os.makedirs(os.path.dirname(os.path.abspath(changelog_path)), exist_ok=True)
        with open(changelog_path, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return existing


def parse_update_source_input(raw_value: str, default_branch: str = "main") -> dict[str, str]:
    """
    Kullanıcının girdiği kaynağı normalize eder:
    - 'kullanici/repo' veya 'https://github.com/kullanici/repo(/tree/dal)' -> github_repo + branch
    - 'https://.../update_manifest.json' veya yerel dosya/klasör yolu -> manifest_url
    """
    val = (raw_value or "").strip()
    branch = (default_branch or "main").strip() or "main"
    if not val:
        return {"github_repo": "", "branch": branch, "manifest_url": ""}

    if _GITHUB_REPO_RE.match(val) and not os.path.exists(val):
        return {"github_repo": val, "branch": branch, "manifest_url": ""}

    if "github.com/" in val.lower() and not val.lower().endswith(".json"):
        parsed = urllib.parse.urlparse(val if "://" in val else f"https://{val}")
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) >= 2:
            owner = parts[0]
            repo = parts[1][:-4] if parts[1].lower().endswith(".git") else parts[1]
            if len(parts) >= 4 and parts[2] in ("tree", "blob"):
                branch = parts[3]
            return {"github_repo": f"{owner}/{repo}", "branch": branch, "manifest_url": ""}

    return {"github_repo": "", "branch": branch, "manifest_url": val}


class UpdateConfigManager:
    """Güncelleme kaynağı ve otomatik denetim tercihlerini kalıcı olarak yönetir."""

    def __init__(self, config_dir: str = DEFAULT_CONFIG_DIR):
        self.config_dir = config_dir
        self.config_path = os.path.join(config_dir, "update_config.json")
        self.data = self._load()

    def _read_bundled_defaults(self) -> dict:
        defaults = {
            "github_repo": "",
            "branch": "main",
            "manifest_url": "",
            "auto_check": True,
        }
        try:
            bundled_path = get_resource_path(os.path.join("pdf_editor", "config", "update_source.json"))
            if os.path.isfile(bundled_path):
                with open(bundled_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    for k in ("github_repo", "branch", "manifest_url"):
                        if raw.get(k):
                            defaults[k] = str(raw[k]).strip()
        except Exception:
            pass
        return defaults

    def _load(self) -> dict:
        cfg = self._read_bundled_defaults()
        if os.path.isfile(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if isinstance(saved, dict):
                    if "auto_check" in saved:
                        cfg["auto_check"] = bool(saved["auto_check"])
                    # Kullanıcı arayüzden özel bir kaynak girdiyse gömülü kaynağın üzerine yaz
                    for k in ("github_repo", "branch", "manifest_url"):
                        if saved.get(k):
                            cfg[k] = str(saved[k]).strip()
            except Exception:
                pass
        return cfg

    def save(self, source_input: str | None = None, branch: str | None = None, auto_check: bool | None = None):
        if source_input is not None:
            parsed = parse_update_source_input(source_input, default_branch=branch or self.data.get("branch", "main"))
            self.data["github_repo"] = parsed["github_repo"]
            self.data["branch"] = parsed["branch"]
            self.data["manifest_url"] = parsed["manifest_url"]
        elif branch is not None and branch.strip():
            self.data["branch"] = branch.strip()
        if auto_check is not None:
            self.data["auto_check"] = bool(auto_check)

        os.makedirs(self.config_dir, exist_ok=True)
        tmp_path = self.config_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, self.config_path)

    def display_source_string(self) -> str:
        if self.data.get("manifest_url"):
            return str(self.data["manifest_url"])
        if self.data.get("github_repo"):
            br = self.data.get("branch") or "main"
            repo = self.data["github_repo"]
            return repo if br == "main" else f"https://github.com/{repo}/tree/{br}"
        return ""

    def has_configured_source(self) -> bool:
        return bool(self.data.get("github_repo") or self.data.get("manifest_url") or self._find_local_dev_manifest())

    @staticmethod
    def _find_local_dev_manifest() -> str | None:
        """Geliştirici bilgisayarında yayınlanmış yerel Cikti/update_manifest.json varsa bulur."""
        candidates = []
        env_m = os.environ.get("PDFPRO_DEV_MANIFEST", "").strip()
        if env_m:
            candidates.append(env_m)
        desktop_dev = os.path.join(os.path.expanduser("~"), "Desktop", "PDF_Duzenleyici", "Cikti", "update_manifest.json")
        candidates.append(desktop_dev)
        for p in candidates:
            if p and os.path.isfile(p):
                return p
        return None


def _compute_file_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _resolve_relative_asset(asset_ref: str, base_manifest_loc: str) -> str:
    ref = (asset_ref or "").strip()
    if not ref:
        return ""
    if ref.startswith(("http://", "https://", "file://")) or os.path.isabs(ref):
        return ref
    if base_manifest_loc.startswith(("http://", "https://")):
        base_dir_url = base_manifest_loc.rsplit("/", 1)[0] + "/"
        return urllib.parse.urljoin(base_dir_url, ref)
    base_dir = os.path.dirname(os.path.abspath(base_manifest_loc))
    cand = os.path.normpath(os.path.join(base_dir, ref))
    if os.path.exists(cand):
        return cand
    # Cikti/ altındaki manifest kök dizine göre 'Cikti/...' referansı vermiş olabilir
    parent_cand = os.path.normpath(os.path.join(os.path.dirname(base_dir), ref))
    return parent_cand if os.path.exists(parent_cand) else cand


class RemoteUpdaterService:
    """Uzaktan sürüm kontrolü, paket indirme, SHA-256 doğrulama ve atomik kurulum motoru."""

    def __init__(self, config_mgr: UpdateConfigManager | None = None):
        self.config = config_mgr or UpdateConfigManager()

    def _http_get_json(self, url: str, timeout: float = 12.0) -> dict:
        sep = "&" if "?" in url else "?"
        bust_url = f"{url}{sep}_ts={int(time.time())}" if url.startswith(("http://", "https://")) else url
        req = urllib.request.Request(
            bust_url,
            headers={
                "User-Agent": UPDATER_USER_AGENT,
                "Accept": "application/json",
                "Cache-Control": "no-cache",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8-sig", errors="replace")
        return json.loads(raw)

    def _read_manifest_from_location(self, loc: str, timeout: float = 12.0) -> tuple[dict, str]:
        target = loc.strip()
        if target.startswith("file://"):
            parsed = urllib.parse.urlparse(target)
            target = urllib.request.url2pathname(parsed.path)
        if not target.startswith(("http://", "https://")):
            if os.path.isdir(target):
                target = os.path.join(target, "update_manifest.json")
            if not os.path.isfile(target):
                raise FileNotFoundError(f"Güncelleme manifest dosyası bulunamadı: {target}")
            with open(target, "r", encoding="utf-8-sig") as f:
                return json.load(f), target
        return self._http_get_json(target, timeout=timeout), target

    def _evaluate_manifest(
        self,
        manifest: dict,
        manifest_loc: str,
        source_label: str,
        github_zipball_fallback: str = "",
    ) -> UpdateCheckResult:
        cur_ver = APP_VERSION
        rem_ver = str(manifest.get("version") or "").strip().lstrip("vV")
        if not rem_ver:
            raise ValueError("Güncelleme manifestinde geçerli 'version' alanı bulunamadı.")

        min_rt = str(manifest.get("min_runtime_version") or "2.2.0").strip()
        notes = str(manifest.get("notes") or manifest.get("release_notes") or "").strip()
        pub_at = str(manifest.get("published_at") or "").strip()
        merged_hist = merge_release_histories(
            manifest.get("release_history"),
            load_local_changelog(),
            remote_version=rem_ver,
            remote_notes=notes,
            remote_date=pub_at,
        )

        if not is_newer_version(rem_ver, cur_ver):
            return UpdateCheckResult(
                has_update=False,
                current_version=cur_ver,
                remote_version=rem_ver,
                release_notes=notes,
                published_at=pub_at,
                min_runtime_version=min_rt,
                source_label=source_label,
                status_message=f"Uygulamanız güncel (v{cur_ver}).",
                release_history=merged_hist,
            )

        patch_raw = str(manifest.get("patch_url") or "").strip()
        inst_raw = str(manifest.get("installer_url") or "").strip()
        rt_ok = is_runtime_compatible(min_rt, BUILTIN_RUNTIME_VERSION)

        if rt_ok and (patch_raw or github_zipball_fallback):
            if patch_raw == "github_zipball" and github_zipball_fallback:
                dl_url = github_zipball_fallback
            else:
                dl_url = _resolve_relative_asset(patch_raw, manifest_loc) if patch_raw else github_zipball_fallback
            return UpdateCheckResult(
                has_update=True,
                current_version=cur_ver,
                remote_version=rem_ver,
                delivery_kind="patch_zip",
                download_url=dl_url,
                sha256=str(manifest.get("patch_sha256") or "").strip().lower(),
                size_bytes=int(manifest.get("patch_size") or 0),
                release_notes=notes,
                published_at=pub_at,
                min_runtime_version=min_rt,
                source_label=source_label,
                status_message=f"Yeni sürüm bulundu: v{rem_ver} (Hızlı Kod Güncellemesi)",
                release_history=merged_hist,
            )

        if inst_raw:
            dl_url = _resolve_relative_asset(inst_raw, manifest_loc)
            return UpdateCheckResult(
                has_update=True,
                current_version=cur_ver,
                remote_version=rem_ver,
                delivery_kind="installer_exe",
                download_url=dl_url,
                sha256=str(manifest.get("installer_sha256") or "").strip().lower(),
                size_bytes=int(manifest.get("installer_size") or 0),
                release_notes=notes,
                published_at=pub_at,
                min_runtime_version=min_rt,
                source_label=source_label,
                status_message=f"Yeni sürüm bulundu: v{rem_ver} (Tam Kurulum Güncellemesi)",
                release_history=merged_hist,
            )

        raise RuntimeError(
            f"Yeni sürüm (v{rem_ver}) bulundu ancak uyumlu bir indirme paketi tanımlanmamış "
            f"(Gerekli çekirdek: v{min_rt}, Kurulu çekirdek: v{BUILTIN_RUNTIME_VERSION})."
        )

    def _check_github_releases_fallback(self, repo: str, branch: str, timeout: float) -> UpdateCheckResult:
        api_url = f"https://api.github.com/repos/{repo}/releases/latest"
        rel = self._http_get_json(api_url, timeout=timeout)
        rem_ver = str(rel.get("tag_name") or "").strip().lstrip("vV")
        notes = str(rel.get("body") or "").strip()
        pub_at = str(rel.get("published_at") or "").strip()
        if not rem_ver:
            raise RuntimeError("GitHub Releases üzerinde yayınlanmış bir sürüm etiketi bulunamadı.")
        merged_hist = merge_release_histories(
            None,
            load_local_changelog(),
            remote_version=rem_ver,
            remote_notes=notes,
            remote_date=pub_at,
        )

        if not is_newer_version(rem_ver, APP_VERSION):
            return UpdateCheckResult(
                has_update=False,
                current_version=APP_VERSION,
                remote_version=rem_ver,
                release_notes=notes,
                published_at=pub_at,
                source_label=f"GitHub ({repo})",
                status_message=f"Uygulamanız güncel (v{APP_VERSION}).",
                release_history=merged_hist,
            )

        assets = rel.get("assets") or []
        patch_asset = next((a for a in assets if str(a.get("name", "")).lower().endswith(".zip")), None)
        exe_asset = next((a for a in assets if str(a.get("name", "")).lower().endswith(".exe")), None)

        def _asset_sha(asset: dict) -> str:
            dg = str(asset.get("digest") or "").strip().lower()
            if dg.startswith("sha256:"):
                dg = dg[len("sha256:") :].strip()
            return dg if _is_valid_sha256_hex(dg) else ""

        if patch_asset:
            return UpdateCheckResult(
                has_update=True,
                current_version=APP_VERSION,
                remote_version=rem_ver,
                delivery_kind="patch_zip",
                download_url=str(patch_asset["browser_download_url"]),
                sha256=_asset_sha(patch_asset),
                size_bytes=int(patch_asset.get("size") or 0),
                release_notes=notes,
                published_at=pub_at,
                source_label=f"GitHub Releases ({repo})",
                status_message=f"Yeni sürüm bulundu: v{rem_ver}",
                release_history=merged_hist,
            )
        if exe_asset:
            return UpdateCheckResult(
                has_update=True,
                current_version=APP_VERSION,
                remote_version=rem_ver,
                delivery_kind="installer_exe",
                download_url=str(exe_asset["browser_download_url"]),
                sha256=_asset_sha(exe_asset),
                size_bytes=int(exe_asset.get("size") or 0),
                release_notes=notes,
                published_at=pub_at,
                source_label=f"GitHub Releases ({repo})",
                status_message=f"Yeni sürüm bulundu: v{rem_ver} (Tam Kurulum)",
                release_history=merged_hist,
            )
        # Release etiketi var ama asset eklenmemişse doğrudan tag/branch kaynak zipball kullan
        tag_name = str(rel.get("tag_name") or branch).strip()
        zipball = f"https://codeload.github.com/{repo}/zip/refs/tags/{tag_name}"
        return UpdateCheckResult(
            has_update=True,
            current_version=APP_VERSION,
            remote_version=rem_ver,
            delivery_kind="patch_zip",
            download_url=zipball,
            release_notes=notes,
            published_at=pub_at,
            source_label=f"GitHub ({repo})",
            status_message=f"Yeni sürüm bulundu: v{rem_ver}",
            release_history=merged_hist,
        )

    def check_for_updates(self, timeout: float = 12.0) -> UpdateCheckResult:
        """Yapılandırılmış uzak kaynaktan (GitHub, URL veya yerel geliştirici paketi) güncelleme denetler."""
        manifest_url = str(self.config.data.get("manifest_url") or "").strip()
        github_repo = str(self.config.data.get("github_repo") or "").strip()
        branch = str(self.config.data.get("branch") or "main").strip() or "main"

        if manifest_url:
            manifest, resolved_loc = self._read_manifest_from_location(manifest_url, timeout=timeout)
            return self._evaluate_manifest(manifest, resolved_loc, source_label=manifest_url)

        if github_repo:
            raw_manifest_url = f"https://raw.githubusercontent.com/{github_repo}/{branch}/update_manifest.json"
            zipball_url = f"https://codeload.github.com/{github_repo}/zip/refs/heads/{branch}"
            try:
                manifest = self._http_get_json(raw_manifest_url, timeout=timeout)
                return self._evaluate_manifest(
                    manifest,
                    raw_manifest_url,
                    source_label=f"GitHub ({github_repo}@{branch})",
                    github_zipball_fallback=zipball_url,
                )
            except urllib.error.HTTPError as http_err:
                if http_err.code == 404:
                    return self._check_github_releases_fallback(github_repo, branch, timeout=timeout)
                raise RuntimeError(f"GitHub sunucu hatası (HTTP {http_err.code}): {http_err.reason}") from http_err
            except urllib.error.URLError as url_err:
                raise RuntimeError(f"İnternet/sunucu bağlantısı kurulamadı: {url_err.reason}") from url_err

        local_dev = self.config._find_local_dev_manifest()
        if local_dev:
            manifest, resolved_loc = self._read_manifest_from_location(local_dev, timeout=timeout)
            return self._evaluate_manifest(manifest, resolved_loc, source_label="Yerel Yayın Klasörü (Cikti)")

        raise RuntimeError(
            "Henüz bir uzak güncelleme adresi tanımlanmadı.\n"
            "Aşağıdaki 'Güncelleme Kaynağı' kutusuna GitHub deponuzu (ör. kullanici/pdf-duzenleyici-pro) "
            "veya manifest adresini girip kaydedebilirsiniz."
        )

    def _download_to_file(
        self,
        src: str,
        dest_path: str,
        expected_size: int = 0,
        max_bytes: int = MAX_INSTALLER_DOWNLOAD_BYTES,
        progress_cb: Callable[[float, str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ):
        target = src.strip()
        if target.startswith("file://"):
            parsed = urllib.parse.urlparse(target)
            target = urllib.request.url2pathname(parsed.path)

        if not target.startswith(("http://", "https://")):
            if not os.path.isfile(target):
                raise FileNotFoundError(f"Güncelleme paketi bulunamadı: {target}")
            if max_bytes > 0 and os.path.getsize(target) > max_bytes:
                raise RuntimeError("Güvenlik hatası: Yerel güncelleme dosyası izin verilen boyut sınırını aşıyor.")
            shutil.copy2(target, dest_path)
            if progress_cb is not None:
                progress_cb(0.75, "Güncelleme paketi kopyalandı...")
            return

        req = urllib.request.Request(
            target,
            headers={"User-Agent": UPDATER_USER_AGENT, "Cache-Control": "no-cache"},
        )
        with urllib.request.urlopen(req, timeout=30.0) as resp, open(dest_path, "wb") as out_f:
            total = int(resp.headers.get("Content-Length") or expected_size or 0)
            if max_bytes > 0 and total > max_bytes:
                raise RuntimeError("Güvenlik hatası: Güncelleme dosyası izin verilen maksimum indirme boyutunu aşıyor.")
            downloaded = 0
            last_report = 0.0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("Güncelleme indirme işlemi iptal edildi.")
                chunk = resp.read(65536)
                if not chunk:
                    break
                downloaded += len(chunk)
                if max_bytes > 0 and downloaded > max_bytes:
                    raise RuntimeError("Güvenlik hatası: İndirilen veri izin verilen boyut sınırını aştı.")
                out_f.write(chunk)
                now = time.monotonic()
                if progress_cb is not None and (now - last_report >= 0.06 or (total and downloaded >= total)):
                    last_report = now
                    if total > 0:
                        frac = min(1.0, downloaded / total)
                        mb_d = downloaded / (1024 * 1024)
                        mb_t = total / (1024 * 1024)
                        size_txt = f"{downloaded // 1024} / {total // 1024} KB" if total < 1024 * 1024 else f"{mb_d:.1f} / {mb_t:.1f} MB"
                        progress_cb(frac * 0.78, f"İndiriliyor: {size_txt} (%{int(frac * 100)})")
                    else:
                        progress_cb(0.45, f"İndiriliyor: {downloaded // 1024} KB...")

    def download_and_apply_update(
        self,
        info: UpdateCheckResult,
        progress_cb: Callable[[float, str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[str, str]:
        """
        Güncellemeyi indirir, doğrular ve uygular.
        Dönüş: (sonuç_türü, hedef_yol_veya_mesaj)
        - ('overlay_installed', overlay_dir): Hızlı kod katmanı kuruldu; yeniden başlatma yeterli.
        - ('installer_ready', setup_exe_path): Tam kurulum EXE indirildi ve doğrulandı.
        """
        if not info.has_update or not info.download_url:
            raise ValueError("Uygulanacak geçerli bir güncelleme bilgisi yok.")

        if info.delivery_kind == "patch_zip":
            return self._install_patch_zip(info, progress_cb=progress_cb, cancel_event=cancel_event)
        if info.delivery_kind == "installer_exe":
            return self._prepare_installer_exe(info, progress_cb=progress_cb, cancel_event=cancel_event)
        raise ValueError(f"Bilinmeyen güncelleme paket türü: {info.delivery_kind}")

    def _install_patch_zip(
        self,
        info: UpdateCheckResult,
        progress_cb: Callable[[float, str], None] | None,
        cancel_event: threading.Event | None,
    ) -> tuple[str, str]:
        update_root = get_app_update_root()
        os.makedirs(update_root, exist_ok=True)
        staging_dir = os.path.join(update_root, "app_update_staging")
        final_dir = os.path.join(update_root, "app_update")
        backup_dir = os.path.join(update_root, "app_update_prev")

        shutil.rmtree(staging_dir, ignore_errors=True)
        os.makedirs(staging_dir, exist_ok=True)

        with tempfile.TemporaryDirectory() as tmp:
            if not _is_valid_sha256_hex(info.sha256):
                shutil.rmtree(staging_dir, ignore_errors=True)
                raise RuntimeError(
                    "Güvenlik hatası: Güncelleme paketinin SHA-256 doğrulama imzası eksik veya geçersiz."
                )
            zip_path = os.path.join(tmp, "update_pkg.zip")
            if progress_cb is not None:
                progress_cb(0.05, f"v{info.remote_version} güncelleme paketi indiriliyor...")
            self._download_to_file(
                info.download_url,
                zip_path,
                expected_size=info.size_bytes,
                max_bytes=MAX_PATCH_DOWNLOAD_BYTES,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )

            actual_sha = _compute_file_sha256(zip_path)
            if actual_sha.lower() != info.sha256.lower():
                shutil.rmtree(staging_dir, ignore_errors=True)
                raise RuntimeError(
                    "İndirilen güncelleme paketinin bütünlük doğrulaması (SHA-256) başarısız oldu!"
                )

            if progress_cb is not None:
                progress_cb(0.84, "Paket doğrulanıyor ve çıkartılıyor...")

            with zipfile.ZipFile(zip_path, "r") as zf:
                names = [n.replace("\\", "/") for n in zf.namelist() if not n.endswith("/")]
                # Hem doğrudan 'pdf_editor/__init__.py' hem de GitHub zipball '<repo>-<branch>/pdf_editor/__init__.py' destekle
                prefix = None
                for nm in names:
                    if nm == "pdf_editor/__init__.py":
                        prefix = ""
                        break
                    if nm.endswith("/pdf_editor/__init__.py"):
                        prefix = nm[: -len("pdf_editor/__init__.py")]
                        break
                if prefix is None:
                    shutil.rmtree(staging_dir, ignore_errors=True)
                    raise RuntimeError("Güncelleme arşivi içinde geçerli 'pdf_editor' modülü bulunamadı.")

                extracted_py_files: list[str] = []
                abs_staging = os.path.abspath(staging_dir)
                total_uncompressed = 0
                file_count = 0
                for member in zf.infolist():
                    norm_name = member.filename.replace("\\", "/")
                    if norm_name.endswith("/") or not norm_name.startswith(prefix + "pdf_editor/"):
                        continue
                    file_count += 1
                    if file_count > MAX_PATCH_FILES:
                        shutil.rmtree(staging_dir, ignore_errors=True)
                        raise RuntimeError("Güvenlik hatası: Arşiv dosya sayısı üst sınırını aşıyor.")
                    rel_target = norm_name[len(prefix) :]
                    dest_file = os.path.abspath(os.path.join(staging_dir, rel_target))
                    if os.path.commonpath([abs_staging, dest_file]) != abs_staging:
                        shutil.rmtree(staging_dir, ignore_errors=True)
                        raise RuntimeError("Güvenlik hatası: Arşivde geçersiz dosya yolu tespit edildi.")
                    os.makedirs(os.path.dirname(dest_file), exist_ok=True)
                    with zf.open(member, "r") as src_f, open(dest_file, "wb") as dst_f:
                        while True:
                            chunk = src_f.read(65536)
                            if not chunk:
                                break
                            total_uncompressed += len(chunk)
                            if total_uncompressed > MAX_PATCH_UNZIP_BYTES:
                                shutil.rmtree(staging_dir, ignore_errors=True)
                                raise RuntimeError(
                                    "Güvenlik hatası: Açılmış güncelleme paketi boyut sınırını (200 MB) aşıyor."
                                )
                            dst_f.write(chunk)
                    if dest_file.endswith(".py"):
                        extracted_py_files.append(dest_file)

                if not extracted_py_files:
                    shutil.rmtree(staging_dir, ignore_errors=True)
                    raise RuntimeError("Güncelleme paketinden hiçbir Python modülü çıkarılamadı.")

                # Aktifleştirmeden önce tüm Python dosyalarının sözdizimi sağlamlığını doğrula!
                for py_file in extracted_py_files:
                    with open(py_file, "rb") as pf:
                        src_bytes = pf.read()
                    compile(src_bytes, py_file, "exec")

            meta = {
                "version": info.remote_version,
                "min_runtime_version": info.min_runtime_version or RUNTIME_VERSION,
                "installed_at": datetime.now(timezone.utc).isoformat(),
                "source": info.source_label,
                "notes": info.release_notes,
            }
            with open(os.path.join(staging_dir, "overlay_meta.json"), "w", encoding="utf-8") as mf:
                json.dump(meta, mf, ensure_ascii=False, indent=2)

        if progress_cb is not None:
            progress_cb(0.95, "Yeni sürüm devreye alınıyor...")

        shutil.rmtree(backup_dir, ignore_errors=True)
        shutil.rmtree(os.path.join(update_root, "app_update_rollback"), ignore_errors=True)
        try:
            if os.path.isdir(final_dir):
                os.replace(final_dir, backup_dir)
            os.replace(staging_dir, final_dir)
        except Exception:
            if not os.path.isdir(final_dir) and os.path.isdir(backup_dir):
                try:
                    os.replace(backup_dir, final_dir)
                except Exception:
                    pass
            raise
        _clear_overlay_boot_state(update_root)
        # Yedek klasörünü yalnızca yeni katman başarıyla devralındıktan sonra temizle
        shutil.rmtree(backup_dir, ignore_errors=True)

        if progress_cb is not None:
            progress_cb(1.0, f"✓ v{info.remote_version} güncellemesi hazır!")
        return "overlay_installed", final_dir

    def _prepare_installer_exe(
        self,
        info: UpdateCheckResult,
        progress_cb: Callable[[float, str], None] | None,
        cancel_event: threading.Event | None,
    ) -> tuple[str, str]:
        if not _is_valid_sha256_hex(info.sha256):
            raise RuntimeError(
                "Güvenlik hatası: Kurulum dosyasının SHA-256 doğrulama imzası eksik veya geçersiz."
            )
        dl_dir = tempfile.mkdtemp(prefix="pdfpro_setup_")
        safe_ver = re.sub(r"[^0-9A-Za-z_.-]", "_", info.remote_version or "latest")
        out_exe = os.path.join(dl_dir, f"PDF_Duzenleyici_Pro_Update_{safe_ver}.exe")
        if progress_cb is not None:
            progress_cb(0.04, f"v{info.remote_version} kurulum paketi indiriliyor...")
        try:
            self._download_to_file(
                info.download_url,
                out_exe,
                expected_size=info.size_bytes,
                max_bytes=MAX_INSTALLER_DOWNLOAD_BYTES,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )
            with open(out_exe, "rb") as f:
                magic = f.read(2)
            if magic != b"MZ":
                raise RuntimeError("İndirilen dosya geçerli bir Windows kurulum (.exe) dosyası değil.")

            actual_sha = _compute_file_sha256(out_exe)
            if actual_sha.lower() != info.sha256.lower():
                raise RuntimeError("İndirilen kurulum EXE dosyasının SHA-256 doğrulaması başarısız oldu!")
        except Exception:
            shutil.rmtree(dl_dir, ignore_errors=True)
            raise

        if progress_cb is not None:
            progress_cb(1.0, f"✓ v{info.remote_version} kurulum paketi hazır!")
        return "installer_ready", out_exe

    @staticmethod
    def reset_active_overlay():
        """Kurulu uzaktan güncelleme katmanını kaldırıp EXE'nin gömülü sürümüne geri döndürür."""
        overlay_dir = os.path.join(get_app_update_root(), "app_update")
        if os.path.isdir(overlay_dir):
            shutil.rmtree(overlay_dir, ignore_errors=True)


def launch_restart_or_installer(
    apply_kind: str,
    target_path: str = "",
    reopen_pdf_path: str | None = None,
):
    """
    Mevcut uygulama kapanırken yeni sürümü otomatik olarak başlatır:
    - 'overlay_installed': Doğrudan mevcut EXE'yi (veya Python betiğini) yeni katmanla yeniden başlatır.
    - 'installer_ready': Arka planda sessiz kurulum EXE'sini çalıştırıp tamamlanınca uygulamayı tekrar açar.
    """
    pid = os.getpid()
    is_frozen = bool(getattr(sys, "frozen", False))
    no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

    if apply_kind == "installer_ready" and sys.platform == "win32":
        install_exe = os.path.join(
            os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
            "Programs",
            "PDF Duzenleyici Pro",
            "PDF Duzenleyici Pro.exe",
        )
        ps_dir = tempfile.mkdtemp(prefix="pdfpro_ps_")
        ps_helper = os.path.join(ps_dir, f"run_setup_{pid}.ps1")
        q_overlay = _ps_single_quote(os.path.join(get_app_update_root(), "app_update"))
        q_target = _ps_single_quote(target_path)
        q_install = _ps_single_quote(install_exe)
        q_setup_dir = _ps_single_quote(os.path.dirname(target_path)) if "pdfpro_setup_" in os.path.basename(os.path.dirname(target_path)) else ""
        has_pdf = bool(reopen_pdf_path and os.path.isfile(reopen_pdf_path))
        q_pdf_arg = _ps_single_quote(f'"{reopen_pdf_path}"') if has_pdf else ""
        script = (
            f"try {{ Wait-Process -Id {pid} -Timeout 15 -ErrorAction SilentlyContinue }} catch {{}}\n"
            f"Start-Sleep -Milliseconds 350\n"
            f"if (Test-Path -LiteralPath '{q_overlay}') {{ Remove-Item -LiteralPath '{q_overlay}' -Recurse -Force -ErrorAction SilentlyContinue }}\n"
            f"Start-Process -FilePath '{q_target}' -ArgumentList '/Q','/C:\"wscript.exe kur_gizli.vbs -Silent\"' -Wait\n"
            + (
                f"if (Test-Path -LiteralPath '{q_setup_dir}') {{ Remove-Item -LiteralPath '{q_setup_dir}' -Recurse -Force -ErrorAction SilentlyContinue }}\n"
                if q_setup_dir
                else ""
            )
            + f"if (Test-Path -LiteralPath '{q_install}') {{\n"
            + (
                f"    Start-Process -FilePath '{q_install}' -ArgumentList '{q_pdf_arg}'\n"
                if q_pdf_arg
                else f"    Start-Process -FilePath '{q_install}'\n"
            )
            + "}\n"
            + f"Remove-Item -LiteralPath '{_ps_single_quote(ps_dir)}' -Recurse -Force -ErrorAction SilentlyContinue\n"
        )
        with open(ps_helper, "w", encoding="utf-8-sig") as f:
            f.write(script)
        subprocess.Popen(
            [_resolve_powershell_exe(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", ps_helper],
            creationflags=no_win,
        )
        return

    # Hızlı Katman (Overlay) Yeniden Başlatma
    if is_frozen:
        cmd = [sys.executable]
    else:
        main_script = os.path.abspath(sys.argv[0] or "main.py")
        cmd = [sys.executable, main_script]
    if reopen_pdf_path and os.path.isfile(reopen_pdf_path):
        cmd.append(reopen_pdf_path)
    popen_kw: dict = {"close_fds": True}
    if sys.platform == "win32":
        popen_kw["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    subprocess.Popen(cmd, **popen_kw)


def _validate_overlay_imports_for_frozen_runtime(pkg_src: str) -> None:
    """Yayınlanacak kod paketinin mevcut dondurulmuş EXE içinde eksik modül içe aktarmadığını doğrular."""
    import ast
    import zipfile as _zf

    exe_cand = os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
        "Programs",
        "PDF Duzenleyici Pro",
        "PDF Duzenleyici Pro.exe",
    )
    avail: set[str] | None = None
    if os.path.isfile(exe_cand):
        try:
            from PyInstaller.archive.readers import CArchiveReader

            arch = CArchiveReader(exe_cand)
            pyz = arch.open_embedded_archive("PYZ.pyz")
            avail = set(arch.toc.keys()) | set(pyz.toc.keys()) | set(sys.builtin_module_names)
            base_lib = os.path.join(os.path.dirname(exe_cand), "_internal", "base_library.zip")
            if os.path.isfile(base_lib):
                with _zf.ZipFile(base_lib) as bz:
                    for n in bz.namelist():
                        avail.add(n.replace("/", ".").removesuffix(".pyc").removesuffix(".__init__"))
            internal_dir = os.path.join(os.path.dirname(exe_cand), "_internal")
            for root, _dirs, files in os.walk(internal_dir):
                rel_d = os.path.relpath(root, internal_dir)
                for fn in files:
                    if fn.endswith(".pyd"):
                        mod = fn.split(".")[0]
                        if rel_d != ".":
                            mod = rel_d.replace(os.sep, ".") + "." + mod
                        avail.add(mod)
        except Exception:
            avail = None

    known_unbundled = {"wave", "uuid", "http.server", "venv", "ensurepip", "turtle", "pdb", "doctest", "unittest"}
    for root, dirs, files in os.walk(pkg_src):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
        for fn in files:
            if not fn.endswith(".py"):
                continue
            full_p = os.path.join(root, fn)
            with open(full_p, "r", encoding="utf-8") as sf:
                tree = ast.parse(sf.read(), filename=full_p)
            rel_p = os.path.relpath(full_p, pkg_src)
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "_validate_overlay_imports_for_frozen_runtime":
                    continue
                if getattr(node, "lineno", 0) and rel_p.replace("\\", "/") == "services/updater.py":
                    # _validate_overlay_imports_for_frozen_runtime yalnizca gelistirme derlemesinde cagrilir
                    val_def = next(
                        (fn for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef) and fn.name == "_validate_overlay_imports_for_frozen_runtime"),
                        None,
                    )
                    if val_def is not None and val_def.lineno <= node.lineno <= (val_def.end_lineno or node.lineno):
                        continue
                mods: list[str] = []
                if isinstance(node, ast.Import):
                    mods.extend(a.name for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mods.append(node.module)
                for m in mods:
                    if m == "__future__" or m.startswith("pdf_editor"):
                        continue
                    top = m.split(".")[0]
                    if m in known_unbundled or top in known_unbundled:
                        raise RuntimeError(f"EXE içinde bulunmayan modül tespit edildi: {m} ({rel_p}:{node.lineno})")
                    if avail is not None and m not in avail and top not in avail:
                        raise RuntimeError(f"Kurulu EXE PYZ arşivinde eksik modül: {m} ({rel_p}:{node.lineno})")


def build_release_update_artifacts(
    project_root: str,
    out_dir: str,
    version: str,
    notes: str = "",
    min_runtime_version: str = RUNTIME_VERSION,
    patch_url_override: str = "",
    installer_exe_path: str = "",
    installer_url_override: str = "",
) -> dict:
    """
    Geliştirici yayın aracı: 'pdf_editor/' kaynak ağacını ~250 KB'lık doğrulanmış
    'guncelleme_paketi.zip' arşivine paketler ve 'update_manifest.json' üretir.
    """
    pkg_src = os.path.join(project_root, "pdf_editor")
    if not os.path.isdir(pkg_src):
        raise FileNotFoundError(f"pdf_editor paket klasörü bulunamadı: {pkg_src}")

    _validate_overlay_imports_for_frozen_runtime(pkg_src)

    os.makedirs(out_dir, exist_ok=True)
    changelog_p = os.path.join(pkg_src, "config", "changelog.json")
    hist_entries = upsert_changelog_entry(changelog_p, version, notes=notes)

    zip_name = "guncelleme_paketi.zip"
    zip_out = os.path.join(out_dir, zip_name)

    with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for root, dirs, files in os.walk(pkg_src):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
            for fn in sorted(files):
                if fn.endswith((".pyc", ".pyo")):
                    continue
                full_p = os.path.join(root, fn)
                rel_p = os.path.relpath(full_p, project_root).replace("\\", "/")
                zf.write(full_p, arcname=rel_p)

    patch_sha = _compute_file_sha256(zip_out)
    patch_size = os.path.getsize(zip_out)

    root_manifest = os.path.join(project_root, "update_manifest.json")
    out_manifest = os.path.join(out_dir, "update_manifest.json")

    def _make_manifest(patch_rel: str, inst_rel: str) -> dict:
        m: dict = {
            "version": version.lstrip("vV"),
            "min_runtime_version": min_runtime_version.lstrip("vV"),
            "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "notes": notes.strip() or f"PDF Düzenleyici Pro v{version.lstrip('vV')} güncellemesi.",
            "patch_url": patch_url_override or patch_rel,
            "patch_sha256": patch_sha,
            "patch_size": patch_size,
            "release_history": hist_entries[:25],
        }
        if installer_exe_path and os.path.isfile(installer_exe_path):
            m["installer_url"] = installer_url_override or inst_rel
            m["installer_sha256"] = _compute_file_sha256(installer_exe_path)
            m["installer_size"] = os.path.getsize(installer_exe_path)
        elif installer_url_override:
            m["installer_url"] = installer_url_override
        return m

    manifest_root_data = _make_manifest(
        f"Cikti/{zip_name}",
        f"Cikti/{os.path.basename(installer_exe_path)}" if installer_exe_path else "",
    )
    manifest_out_data = _make_manifest(
        zip_name,
        os.path.basename(installer_exe_path) if installer_exe_path else "",
    )

    with open(root_manifest, "w", encoding="utf-8") as f:
        json.dump(manifest_root_data, f, ensure_ascii=False, indent=2)
    with open(out_manifest, "w", encoding="utf-8") as f:
        json.dump(manifest_out_data, f, ensure_ascii=False, indent=2)

    manifest = manifest_root_data

    return {
        "zip_path": zip_out,
        "root_manifest": root_manifest,
        "out_manifest": out_manifest,
        "manifest": manifest,
        "changelog_entries": hist_entries,
    }
