"""
PDF Düzenleyici Pro — Tek Komutla Uzaktan Güncelleme Paketi Yayınlama Aracı.

Kullanım Örnekleri:
1) Yeni bir özellik geliştirdikten sonra sürümü otomatik artırıp (~250 KB) güncelleme paketi üretmek:
   python guncelleme_yayinla.py --notes "Yeni özellikler ve hız iyileştirmeleri eklendi"

2) GitHub deposuna bağlayıp otomatik göndermek (arkadaşlarınız 'Güncelle' diyerek anında çeker):
   python guncelleme_yayinla.py --repo kullaniciadi/pdf-duzenleyici-pro --notes "Yeni güncelleme" --push

3) Mevcut sürüm numarasını değiştirmeden paketi yenilemek:
   python guncelleme_yayinla.py --keep-version --notes "İlk yayın paketi"
"""

import argparse
import json
import os
import re
import subprocess
import sys

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from pdf_editor.config.version import APP_VERSION, RUNTIME_VERSION, parse_version_tuple  # noqa: E402
from pdf_editor.services.updater import (  # noqa: E402
    build_release_update_artifacts,
    parse_update_source_input,
    render_changelog_markdown,
)


def _bump_semver(ver: str, part: str = "patch") -> str:
    nums = list(parse_version_tuple(ver)[:3])
    if part == "major":
        return f"{nums[0] + 1}.0.0"
    if part == "minor":
        return f"{nums[0]}.{nums[1] + 1}.0"
    return f"{nums[0]}.{nums[1]}.{nums[2] + 1}"


def _write_app_version(new_ver: str, sync_builtin_exe: bool = False):
    ver_py = os.path.join(PROJECT_ROOT, "pdf_editor", "config", "version.py")
    with open(ver_py, "r", encoding="utf-8") as f:
        txt = f.read()
    txt = re.sub(r'^APP_VERSION\s*=\s*"[^"]+"', f'APP_VERSION = "{new_ver}"', txt, count=1, flags=re.MULTILINE)
    with open(ver_py, "w", encoding="utf-8") as f:
        f.write(txt)

    if sync_builtin_exe:
        main_py = os.path.join(PROJECT_ROOT, "main.py")
        with open(main_py, "r", encoding="utf-8") as f:
            mtxt = f.read()
        mtxt = re.sub(
            r'^_BUILTIN_VERSION\s*=\s*"[^"]+"',
            f'_BUILTIN_VERSION = "{new_ver}"',
            mtxt,
            count=1,
            flags=re.MULTILINE,
        )
        with open(main_py, "w", encoding="utf-8") as f:
            f.write(mtxt)


def _update_bundled_source_config(raw_source: str, branch: str):
    parsed = parse_update_source_input(raw_source, default_branch=branch)
    cfg_path = os.path.join(PROJECT_ROOT, "pdf_editor", "config", "update_source.json")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(parsed, f, ensure_ascii=False, indent=2)
    print(f"[OK] Gömülü güncelleme kaynağı güncellendi: {parsed}")


def main():
    ap = argparse.ArgumentParser(description="PDF Düzenleyici Pro uzaktan güncelleme paketi oluşturucu.")
    ap.add_argument("--version", default="", help="Açık sürüm numarası (ör. 2.2.1)")
    ap.add_argument("--bump", choices=["patch", "minor", "major"], default="patch", help="Sürüm artış basamağı")
    ap.add_argument("--keep-version", action="store_true", help="Mevcut APP_VERSION numarasını koru")
    ap.add_argument("--sync-exe-base", action="store_true", help="main.py içindeki gömülü EXE sürümünü de eşitle")
    ap.add_argument("--notes", default="", help="Kullanıcılara gösterilecek sürüm/değişiklik notları")
    ap.add_argument("--repo", default="", help="GitHub deposu (ör. kullanici/pdf-duzenleyici-pro)")
    ap.add_argument("--branch", default="main", help="GitHub dal adı (varsayılan: main)")
    ap.add_argument("--manifest-url", default="", help="Özel manifest URL adresi")
    ap.add_argument("--push", action="store_true", help="Git commit + push ile GitHub'a otomatik gönder")
    args = ap.parse_args()

    if args.repo or args.manifest_url:
        _update_bundled_source_config(args.repo or args.manifest_url, args.branch)

    if args.version.strip():
        target_ver = args.version.strip().lstrip("vV")
    elif args.keep_version:
        target_ver = APP_VERSION
    else:
        target_ver = _bump_semver(APP_VERSION, args.bump)

    _write_app_version(target_ver, sync_builtin_exe=args.sync_exe_base)

    out_dir = os.path.join(PROJECT_ROOT, "Cikti")
    exe_cand = os.path.join(out_dir, "PDF_Duzenleyici_Pro_Kurulum.exe")
    inst_url_ov = ""
    cfg_p = os.path.join(PROJECT_ROOT, "pdf_editor", "config", "update_source.json")
    if os.path.isfile(cfg_p):
        try:
            with open(cfg_p, "r", encoding="utf-8") as cf:
                cfg_repo = str((json.load(cf) or {}).get("github_repo") or "").strip()
            if cfg_repo:
                inst_url_ov = f"https://github.com/{cfg_repo}/releases/latest/download/PDF_Duzenleyici_Pro_Kurulum.exe"
        except Exception:
            pass
    res = build_release_update_artifacts(
        project_root=PROJECT_ROOT,
        out_dir=out_dir,
        version=target_ver,
        notes=args.notes,
        min_runtime_version=RUNTIME_VERSION,
        installer_exe_path=exe_cand if os.path.isfile(exe_cand) else "",
        installer_url_override=inst_url_ov,
    )

    changelog_md = os.path.join(PROJECT_ROOT, "CHANGELOG.md")
    with open(changelog_md, "w", encoding="utf-8") as cf_md:
        cf_md.write(render_changelog_markdown(res.get("changelog_entries") or []))

    kb = res["manifest"]["patch_size"] / 1024.0
    print(f"[OK] Sürüm: v{target_ver}")
    print(f"[OK] Hızlı Güncelleme Paketi: {res['zip_path']} ({kb:.1f} KB)")
    print(f"[OK] Manifest Dosyaları: {res['root_manifest']} ve {res['out_manifest']}")
    print(f"[OK] Sürüm Günlüğü: {changelog_md}")

    if args.push:
        git_dir = os.path.join(PROJECT_ROOT, ".git")
        if not os.path.isdir(git_dir):
            print("[UYARI] Bu klasörde henüz Git deposu (.git) başlatılmamış. Önce GitHub deponuzu bağlayın.")
            return
        stage_items = [
            "update_manifest.json",
            "Cikti/update_manifest.json",
            "Cikti/guncelleme_paketi.zip",
            "pdf_editor",
            "main.py",
            "guncelleme_yayinla.py",
            "CHANGELOG.md",
        ]
        if os.path.isfile(os.path.join(PROJECT_ROOT, "README.md")):
            stage_items.append("README.md")
        subprocess.run(
            ["git", "add", *stage_items],
            cwd=PROJECT_ROOT,
            check=True,
        )
        subprocess.run(["git", "commit", "-m", f"Release v{target_ver}: {args.notes or 'Uzaktan guncelleme'}"], cwd=PROJECT_ROOT, check=False)
        subprocess.run(["git", "push"], cwd=PROJECT_ROOT, check=True)
        print(f"[OK] v{target_ver} GitHub üzerine başarıyla gönderildi!")


if __name__ == "__main__":
    main()
