"""AES-256 PDF şifreleme, izin kısıtlama ve parola/kısıtlama kaldırma çekirdek servisi."""

import os
import tempfile
import pymupdf


def _has_encrypt_dict(doc: pymupdf.Document) -> bool:
    if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False):
        return True
    try:
        kind, _val = doc.xref_get_key(-1, "Encrypt")
        return kind != "null"
    except Exception:
        return False


def inspect_pdf_security(pdf_path: str, password: str | None = None) -> dict:
    """PDF belgesinin mevcut şifreleme ve izin durumunu güvenli biçimde inceler."""
    if not pdf_path or not os.path.isfile(pdf_path):
        raise FileNotFoundError("PDF dosyası bulunamadı.")

    doc = pymupdf.open(pdf_path)
    try:
        needs_pass = bool(doc.needs_pass)
        has_enc = _has_encrypt_dict(doc)
        auth_level = 0
        if needs_pass and password:
            auth_level = int(doc.authenticate(password) or 0)
        elif not needs_pass:
            auth_level = 1

        page_count = int(doc.page_count) if (not needs_pass or auth_level > 0) else 0
        perms = int(getattr(doc, "permissions", -1))

        def _perm(flag_name: str, fallback: int) -> bool:
            if needs_pass and auth_level <= 0:
                return False
            flag = int(getattr(pymupdf, flag_name, fallback))
            return bool(perms & flag)

        can_print = _perm("PDF_PERM_PRINT", 4)
        can_copy = _perm("PDF_PERM_COPY", 16)
        can_modify = _perm("PDF_PERM_MODIFY", 8)
        can_annotate = _perm("PDF_PERM_ANNOTATE", 32)

        if needs_pass and auth_level <= 0:
            summary = "Açılış Parolası Korumalı (Kilitli)"
        elif needs_pass and auth_level > 0:
            summary = f"Açılış Parolalı ({page_count} sayfa • Doğrulandı)"
        elif has_enc:
            summary = f"İzin Kısıtlamalı / Sahip Parolalı ({page_count} sayfa)"
        else:
            summary = f"Şifresiz / Kısıtlamasız ({page_count} sayfa)"

        return {
            "path": os.path.abspath(pdf_path),
            "needs_pass": needs_pass,
            "is_encrypted": has_enc,
            "authenticated": bool(not needs_pass or auth_level > 0),
            "auth_level": auth_level,
            "page_count": page_count,
            "can_print": can_print,
            "can_copy": can_copy,
            "can_modify": can_modify,
            "can_annotate": can_annotate,
            "summary": summary,
        }
    finally:
        doc.close()


def build_pdf_permissions_mask(
    *,
    allow_print: bool = True,
    allow_copy: bool = True,
    allow_modify: bool = True,
    allow_annotate: bool = True,
) -> int:
    """Seçilen izin bayraklarından PyMuPDF PDF izin bit maskesini oluşturur."""
    mask = 0
    if allow_print:
        mask |= int(getattr(pymupdf, "PDF_PERM_PRINT", 4))
        mask |= int(getattr(pymupdf, "PDF_PERM_PRINT_HQ", 2048))
    if allow_copy:
        mask |= int(getattr(pymupdf, "PDF_PERM_COPY", 16))
        mask |= int(getattr(pymupdf, "PDF_PERM_ACCESSIBILITY", 512))
    if allow_modify:
        mask |= int(getattr(pymupdf, "PDF_PERM_MODIFY", 8))
        mask |= int(getattr(pymupdf, "PDF_PERM_ASSEMBLE", 1024))
    if allow_annotate:
        mask |= int(getattr(pymupdf, "PDF_PERM_ANNOTATE", 32))
        mask |= int(getattr(pymupdf, "PDF_PERM_FORM", 256))
    return mask


def encrypt_pdf_file(
    in_path: str,
    out_path: str,
    *,
    user_password: str = "",
    owner_password: str = "",
    current_password: str | None = None,
    allow_print: bool = True,
    allow_copy: bool = True,
    allow_modify: bool = True,
    allow_annotate: bool = True,
) -> dict:
    """
    PDF belgesini AES-256 şifreleme ve seçilen izin kısıtlamalarıyla atomik olarak kaydeder.
    Kaynak dosyanın üzerine doğrudan kaydetmeyi de veri kaybı riski olmadan destekler.
    """
    if not in_path or not os.path.isfile(in_path):
        raise FileNotFoundError("Şifrelenecek kaynak PDF dosyası bulunamadı.")
    if not out_path:
        raise ValueError("Çıktı dosya yolu belirtilmedi.")

    u_pw = user_password or ""
    o_pw = owner_password or ""
    if not u_pw and not o_pw:
        raise ValueError("Lütfen en az bir Açılış Parolası veya İzin (Sahip) Parolası belirleyin.")
    eff_owner = o_pw if o_pw else u_pw
    perms = build_pdf_permissions_mask(
        allow_print=allow_print,
        allow_copy=allow_copy,
        allow_modify=allow_modify,
        allow_annotate=allow_annotate,
    )

    out_abs = os.path.abspath(out_path)
    out_dir = os.path.dirname(out_abs) or "."
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".enc_", suffix=".pdf", dir=out_dir)
    os.close(fd)

    page_cnt = 0
    try:
        doc = pymupdf.open(in_path)
        try:
            if doc.needs_pass:
                if not current_password or not doc.authenticate(current_password):
                    raise ValueError("Kaynak PDF şifreli; lütfen mevcut parolayı doğru girin.")
            page_cnt = int(doc.page_count)
            doc.save(
                tmp_path,
                garbage=3,
                deflate=True,
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                user_pw=u_pw,
                owner_pw=eff_owner,
                permissions=perms,
            )
        finally:
            doc.close()

        # Üzerine taşımadan önce şifreli çıktının sağlamlığını doğrula
        vdoc = pymupdf.open(tmp_path)
        try:
            if u_pw:
                if not vdoc.needs_pass or not vdoc.authenticate(u_pw):
                    raise RuntimeError("Oluşturulan şifreli PDF doğrulama kontrolünden geçemedi.")
            else:
                if vdoc.needs_pass:
                    raise RuntimeError("Yalnızca izin kısıtlamalı PDF beklenirken açılış şifresi oluştu.")
                if not vdoc.authenticate(eff_owner):
                    raise RuntimeError("Sahip parolası doğrulanamadı.")
            if vdoc.page_count != page_cnt:
                raise RuntimeError("Şifreleme sonrası sayfa sayısı uyuşmazlığı tespit edildi.")
        finally:
            vdoc.close()

        os.replace(tmp_path, out_abs)
        return {
            "out_path": out_abs,
            "page_count": page_cnt,
            "has_open_password": bool(u_pw),
            "permissions": perms,
            "size_bytes": os.path.getsize(out_abs),
        }
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def decrypt_pdf_file(
    in_path: str,
    out_path: str,
    *,
    password: str = "",
) -> dict:
    """
    Şifreli veya izin kısıtlamalı PDF belgesinin parolasını ve kısıtlamalarını atomik olarak kaldırır.
    """
    if not in_path or not os.path.isfile(in_path):
        raise FileNotFoundError("Parolası kaldırılacak PDF dosyası bulunamadı.")
    if not out_path:
        raise ValueError("Çıktı dosya yolu belirtilmedi.")

    out_abs = os.path.abspath(out_path)
    out_dir = os.path.dirname(out_abs) or "."
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".dec_", suffix=".pdf", dir=out_dir)
    os.close(fd)

    page_cnt = 0
    try:
        doc = pymupdf.open(in_path)
        try:
            if doc.needs_pass:
                if not password or not doc.authenticate(password):
                    raise ValueError("Girilen parola hatalı; PDF şifresi doğrulanamadı.")
            elif password:
                doc.authenticate(password)
            page_cnt = int(doc.page_count)
            doc.save(
                tmp_path,
                garbage=3,
                deflate=True,
                encryption=pymupdf.PDF_ENCRYPT_NONE,
            )
        finally:
            doc.close()

        vdoc = pymupdf.open(tmp_path)
        try:
            if vdoc.needs_pass or _has_encrypt_dict(vdoc):
                raise RuntimeError("Çıktı PDF üzerinde şifreleme kaydı tamamen kaldırılamadı.")
            if vdoc.page_count != page_cnt:
                raise RuntimeError("Şifre kaldırma sonrası sayfa sayısı uyuşmazlığı tespit edildi.")
        finally:
            vdoc.close()

        os.replace(tmp_path, out_abs)
        return {
            "out_path": out_abs,
            "page_count": page_cnt,
            "size_bytes": os.path.getsize(out_abs),
        }
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise
