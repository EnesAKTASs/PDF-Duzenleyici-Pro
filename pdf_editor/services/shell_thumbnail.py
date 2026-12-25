"""Windows Dosya Gezgini / Masaüstü .pdf ilk sayfa küçük resim (IThumbnailProvider) kayıt servisi."""

import ctypes
import os
import sys
import urllib.parse

THUMB_CLSID = "{D8E4A7C2-5B91-4E3F-9A62-8C1F4D7B3E20}"
THUMB_HANDLER_IID = "{e357fccd-a995-4576-b01f-234630154e96}"
PREVIEW_HANDLER_IID = "{8895b1c6-b41f-4c1c-a562-0d564250836f}"
EDGE_PREVIEW_CLSID = "{3A84F9C2-6164-485C-A7D9-4B27F8AC009E}"
DLLHOST_THUMB_APPID = "{AB8902B4-09CA-4bb6-B78D-A8F59079A8D5}"
THUMB_CLASS_NAME = "PdfDuzenleyiciPro.Shell.PdfThumbProvider"
THUMB_ASSEMBLY_FULLNAME = "PdfProThumbProvider, Version=3.8.0.0, Culture=neutral, PublicKeyToken=null"
PROG_ID = "PDFDuzenleyiciPro.Document"


def resolve_thumb_dll_path() -> str | None:
    """Aktif katman, kurulu EXE veya geliştirme dizinindeki PdfProThumbProvider.dll yolunu döndürür."""
    candidates: list[str] = []
    overlay_dir = os.environ.get("PDFPRO_OVERLAY_DIR", "").strip()
    if overlay_dir:
        candidates.append(os.path.join(overlay_dir, "pdf_editor", "assets", "PdfProThumbProvider.dll"))
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidates.append(os.path.join(exe_dir, "_internal", "pdf_editor", "assets", "PdfProThumbProvider.dll"))
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            candidates.append(os.path.join(meipass, "pdf_editor", "assets", "PdfProThumbProvider.dll"))
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates.append(os.path.join(here, "assets", "PdfProThumbProvider.dll"))

    for c in candidates:
        ab = os.path.abspath(c)
        # Geçici tek-dosya (_MEI*) klasörlerini kalıcı COM kaydına yazma
        if os.path.isfile(ab) and "\\_mei" not in ab.lower():
            return ab
    return None


def _file_url(path: str) -> str:
    norm = os.path.abspath(path).replace("\\", "/")
    if not norm.startswith("/"):
        norm = "/" + norm
    return "file://" + urllib.parse.quote(norm, safe="/:")


def _notify_shell_assoc_changed():
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass


def _reg_get_default(winreg_mod, root, subkey: str) -> str:
    try:
        with winreg_mod.OpenKey(root, subkey, 0, winreg_mod.KEY_READ) as k:
            val, _ = winreg_mod.QueryValueEx(k, "")
            return str(val or "")
    except OSError:
        return ""


def _reg_get_str(winreg_mod, root, subkey: str, name: str) -> str:
    try:
        with winreg_mod.OpenKey(root, subkey, 0, winreg_mod.KEY_READ) as k:
            val, _ = winreg_mod.QueryValueEx(k, name)
            return str(val or "")
    except OSError:
        return ""


def _set_shellex_if_unowned(winreg_mod, subkey: str, target_clsid: str) -> bool:
    """Yalnızca anahtar boşsa veya zaten bizim CLSID'mize aitse yazar (3. parti Adobe/Foxit'i ezmez)."""
    cur_hkcu = _reg_get_default(winreg_mod, winreg_mod.HKEY_CURRENT_USER, subkey)
    if cur_hkcu and cur_hkcu.upper() != target_clsid.upper():
        return False
    if not cur_hkcu:
        cur_hkcr = _reg_get_default(winreg_mod, winreg_mod.HKEY_CLASSES_ROOT, subkey)
        if cur_hkcr and cur_hkcr.upper() != target_clsid.upper():
            return False
    if cur_hkcu.upper() == target_clsid.upper():
        return False
    with winreg_mod.CreateKeyEx(winreg_mod.HKEY_CURRENT_USER, subkey, 0, winreg_mod.KEY_SET_VALUE) as k:
        winreg_mod.SetValueEx(k, "", 0, winreg_mod.REG_SZ, target_clsid)
    return True


def ensure_pdf_thumbnail_handler_registered(
    dll_path: str | None = None,
    *,
    notify_shell: bool = True,
) -> bool:
    """
    Kullanıcı yetkisiyle (HKCU, yönetici izni gerekmeden) Windows Gezgini PDF ilk sayfa + logo rozeti
    küçük resim sağlayıcısını (DllHost.exe COM Surrogate izole modda) kaydeder.
    """
    if sys.platform != "win32":
        return False
    target_dll = os.path.abspath(dll_path) if dll_path else resolve_thumb_dll_path()
    if not target_dll or not os.path.isfile(target_dll):
        return False

    try:
        import winreg
    except ImportError:
        return False

    codebase_url = _file_url(target_dll)
    clsid_key = f"Software\\Classes\\CLSID\\{THUMB_CLSID}"
    inproc_key = f"{clsid_key}\\InprocServer32"

    changed = False
    try:
        cur_cb = _reg_get_str(winreg, winreg.HKEY_CURRENT_USER, inproc_key, "CodeBase")
        cur_cls = _reg_get_str(winreg, winreg.HKEY_CURRENT_USER, inproc_key, "Class")
        if cur_cb != codebase_url or cur_cls != THUMB_CLASS_NAME:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, clsid_key, 0, winreg.KEY_SET_VALUE) as ck:
                winreg.SetValueEx(ck, "", 0, winreg.REG_SZ, "PDF Düzenleyici Pro İlk Sayfa Önizleme")
                winreg.SetValueEx(ck, "AppID", 0, winreg.REG_SZ, DLLHOST_THUMB_APPID)
                winreg.SetValueEx(ck, "DisableProcessIsolation", 0, winreg.REG_DWORD, 0)

            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, inproc_key, 0, winreg.KEY_SET_VALUE) as ik:
                winreg.SetValueEx(ik, "", 0, winreg.REG_SZ, "mscoree.dll")
                winreg.SetValueEx(ik, "ThreadingModel", 0, winreg.REG_SZ, "Both")
                winreg.SetValueEx(ik, "Class", 0, winreg.REG_SZ, THUMB_CLASS_NAME)
                winreg.SetValueEx(ik, "Assembly", 0, winreg.REG_SZ, THUMB_ASSEMBLY_FULLNAME)
                winreg.SetValueEx(ik, "RuntimeVersion", 0, winreg.REG_SZ, "v4.0.30319")
                winreg.SetValueEx(ik, "CodeBase", 0, winreg.REG_SZ, codebase_url)
            changed = True

        # 1) Kendi ProgID'miz (varsayılan uygulama seçildiğinde doğrudan kullanılır; çift ikon binmesini kapat)
        own_prog_key = f"Software\\Classes\\{PROG_ID}"
        own_shellex = f"{own_prog_key}\\ShellEx\\{THUMB_HANDLER_IID}"
        if _reg_get_default(winreg, winreg.HKEY_CURRENT_USER, own_shellex).upper() != THUMB_CLSID.upper():
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, own_prog_key, 0, winreg.KEY_SET_VALUE) as pk:
                # Kendi sağ-alt yüksek çözünürlüklü rozetimizi çizdiğimiz için Windows'un kaba tekrarlı ikonunu kapat
                winreg.SetValueEx(pk, "TypeOverlay", 0, winreg.REG_SZ, "")
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, own_shellex, 0, winreg.KEY_SET_VALUE) as sk:
                winreg.SetValueEx(sk, "", 0, winreg.REG_SZ, THUMB_CLSID)
            changed = True

        # Sağ Önizleme Bölmesi (Preview Pane): sistemde Microsoft Edge PDF Preview Handler varsa kendi ProgID'mize bağla
        edge_prev_exists = bool(
            _reg_get_default(winreg, winreg.HKEY_CLASSES_ROOT, f"CLSID\\{EDGE_PREVIEW_CLSID}\\InProcServer32")
        )
        if edge_prev_exists:
            own_prev = f"{own_prog_key}\\ShellEx\\{PREVIEW_HANDLER_IID}"
            if not _reg_get_default(winreg, winreg.HKEY_CURRENT_USER, own_prev):
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, own_prev, 0, winreg.KEY_SET_VALUE) as pvk:
                    winreg.SetValueEx(pvk, "", 0, winreg.REG_SZ, EDGE_PREVIEW_CLSID)
                changed = True

        # 2) Genel .pdf uzantısı (başka bir 3. parti sağlayıcı yoksa)
        if _set_shellex_if_unowned(winreg, f"Software\\Classes\\.pdf\\ShellEx\\{THUMB_HANDLER_IID}", THUMB_CLSID):
            changed = True

        # 3) Kullanıcının mevcut varsayılan .pdf ProgId'si (örn. MSEdgePDF veya ChromePDF — kendi thumbnail sağlayıcısı yoksa)
        user_prog = _reg_get_str(
            winreg,
            winreg.HKEY_CURRENT_USER,
            "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\FileExts\\.pdf\\UserChoice",
            "ProgId",
        )
        if user_prog and user_prog != PROG_ID:
            if _set_shellex_if_unowned(
                winreg,
                f"Software\\Classes\\{user_prog}\\ShellEx\\{THUMB_HANDLER_IID}",
                THUMB_CLSID,
            ):
                changed = True

        if changed and notify_shell:
            _notify_shell_assoc_changed()
        return True
    except OSError:
        return False
