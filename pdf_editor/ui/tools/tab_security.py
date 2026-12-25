"""Sekme 6: PDF Şifreleme (AES-256) ve Parola / Kısıtlama Kaldırma Aracı."""

import os
import threading
from tkinter import filedialog, messagebox
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY
from pdf_editor.core.pdf_security import (
    decrypt_pdf_file,
    encrypt_pdf_file,
    inspect_pdf_security,
)
from pdf_editor.ui.popups import prompt_pdf_password


class SecurityTab:
    """AES-256 ile PDF şifreleme, izin kısıtlama ve mevcut parolayı kaldırma sekmesi."""

    def __init__(self, parent, window: ctk.CTkToplevel, set_status):
        self.parent = parent
        self.window = window
        self.set_status = set_status

        self.selected_path: str | None = None
        self._known_password: str = ""
        self.is_working: bool = False
        self._mode: str = "encrypt"  # 'encrypt' | 'decrypt'

        self._build_ui()

    def _build_ui(self):
        self.parent.grid_columnconfigure(0, weight=1)
        self.parent.grid_rowconfigure(2, weight=1)

        # 1) Dosya seçim kartı
        file_card = ctk.CTkFrame(
            self.parent,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        file_card.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 8))

        f_row = ctk.CTkFrame(file_card, fg_color="transparent")
        f_row.pack(fill="x", padx=12, pady=10)

        ctk.CTkButton(
            f_row,
            text="PDF Dosyası Seç",
            command=self.select_pdf_file,
            width=144,
            height=34,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        ).pack(side="left", padx=(0, 10))

        info_col = ctk.CTkFrame(f_row, fg_color="transparent")
        info_col.pack(side="left", fill="x", expand=True)

        self.lbl_file = ctk.CTkLabel(
            info_col,
            text="Henüz bir PDF dosyası seçilmedi.",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=COLORS["text_muted"],
        )
        self.lbl_file.pack(fill="x")

        self.lbl_sec_badge = ctk.CTkLabel(
            info_col,
            text="Dosya seçtiğinizde mevcut şifreleme ve izin durumu burada gösterilir.",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        )
        self.lbl_sec_badge.pack(fill="x")

        # 2) İşlem modu seçici
        mode_wrap = ctk.CTkFrame(self.parent, fg_color="transparent")
        mode_wrap.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

        self.mode_seg = ctk.CTkSegmentedButton(
            mode_wrap,
            values=["🔒 PDF Şifrele (AES-256)", "🔓 Parola / Kısıtlama Kaldır"],
            command=self._on_mode_changed,
            height=36,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["peach_bg"],
            selected_hover_color=COLORS["peach_hover"],
            unselected_color=COLORS["tab_bg"],
            unselected_hover_color=COLORS["tab_hover"],
            text_color=COLORS["text_main"],
        )
        self.mode_seg.pack(fill="x")
        self.mode_seg.set("🔒 PDF Şifrele (AES-256)")

        # 3) İçerik kartı
        self.body_card = ctk.CTkFrame(
            self.parent,
            corner_radius=14,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        self.body_card.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 8))
        self.body_card.grid_columnconfigure(0, weight=1)

        self._build_encrypt_panel()
        self._build_decrypt_panel()

        # 4) Alt uygulama butonu
        bottom_bar = ctk.CTkFrame(self.parent, fg_color="transparent")
        bottom_bar.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 6))
        bottom_bar.grid_columnconfigure(0, weight=1)

        self.btn_action = ctk.CTkButton(
            bottom_bar,
            text="🔒 AES-256 ile Şifrele ve Kaydet",
            command=self.run_active_action,
            height=44,
            corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
        )
        self.btn_action.grid(row=0, column=0, sticky="ew")
        self._sync_mode_panels()

    def _build_encrypt_panel(self):
        p = ctk.CTkFrame(self.body_card, fg_color="transparent")
        self.encrypt_panel = p

        ctk.CTkLabel(
            p,
            text="Güçlü AES-256 Şifreleme & Belge İzinleri",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(fill="x", padx=16, pady=(14, 4))

        ctk.CTkLabel(
            p,
            text="Açılış parolası belirlerseniz PDF açılırken şifre sorulur. Yalnızca yazdırma/kopyalama kısıtlamak için açılış parolasını boş bırakıp izin parolası girebilirsiniz.",
            anchor="w",
            justify="left",
            wraplength=820,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).pack(fill="x", padx=16, pady=(0, 12))

        form = ctk.CTkFrame(p, fg_color=COLORS["bg_card"], corner_radius=12, border_width=1, border_color=COLORS["border"])
        form.pack(fill="x", padx=16, pady=(0, 12))
        form.grid_columnconfigure(1, weight=1)

        def _lbl(row: int, txt: str):
            ctk.CTkLabel(
                form,
                text=txt,
                anchor="w",
                font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
                text_color=COLORS["text_main"],
            ).grid(row=row, column=0, sticky="w", padx=(14, 10), pady=8)

        _lbl(0, "Açılış Parolası:")
        self.entry_user_pw = ctk.CTkEntry(
            form,
            height=33,
            corner_radius=8,
            show="•",
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            placeholder_text="PDF açılırken sorulacak parola",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry_user_pw.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=8)

        _lbl(1, "Açılış Parolası (Tekrar):")
        self.entry_user_pw2 = ctk.CTkEntry(
            form,
            height=33,
            corner_radius=8,
            show="•",
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            placeholder_text="Doğrulama için aynı parolayı tekrar yazın",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry_user_pw2.grid(row=1, column=1, sticky="ew", padx=(0, 14), pady=8)

        _lbl(2, "İzin / Sahip Parolası (Opsiyonel):")
        self.entry_owner_pw = ctk.CTkEntry(
            form,
            height=33,
            corner_radius=8,
            show="•",
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            placeholder_text="Boş bırakılırsa açılış parolası kullanılır",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry_owner_pw.grid(row=2, column=1, sticky="ew", padx=(0, 14), pady=8)

        self.var_show_enc_pw = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            form,
            text="Parolaları görünür yap",
            variable=self.var_show_enc_pw,
            command=self._toggle_enc_pw_visibility,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).grid(row=3, column=1, sticky="w", padx=(0, 14), pady=(0, 10))

        perm_box = ctk.CTkFrame(p, fg_color=COLORS["bg_card"], corner_radius=12, border_width=1, border_color=COLORS["border"])
        perm_box.pack(fill="x", padx=16, pady=(0, 10))
        perm_box.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(
            perm_box,
            text="İzin Verilen İşlemler (işaretini kaldırdıklarınız engellenir):",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(10, 6))

        self.var_perm_print = ctk.BooleanVar(value=True)
        self.var_perm_copy = ctk.BooleanVar(value=True)
        self.var_perm_modify = ctk.BooleanVar(value=True)
        self.var_perm_annot = ctk.BooleanVar(value=True)

        for idx, (var, title) in enumerate([
            (self.var_perm_print, "Belgeyi yazdırmaya izin ver (Ctrl+P)"),
            (self.var_perm_copy, "Metin ve görsel kopyalamaya izin ver"),
            (self.var_perm_modify, "Sayfa düzenleme / birleştirmeye izin ver"),
            (self.var_perm_annot, "Not, vurgu ve form doldurmaya izin ver"),
        ]):
            r, c = divmod(idx, 2)
            ctk.CTkCheckBox(
                perm_box,
                text=title,
                variable=var,
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
                text_color=COLORS["text_main"],
            ).grid(row=r + 1, column=c, sticky="w", padx=14, pady=(4, 10 if r == 1 else 4))

    def _build_decrypt_panel(self):
        p = ctk.CTkFrame(self.body_card, fg_color="transparent")
        self.decrypt_panel = p

        ctk.CTkLabel(
            p,
            text="PDF Parolasını ve İzin Kısıtlamalarını Kaldır",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(fill="x", padx=16, pady=(16, 4))

        ctk.CTkLabel(
            p,
            text="Şifresini bildiğiniz bir PDF'in açılış parolasını ve yazdırma/kopyalama engellerini tamamen kaldırarak her cihazda doğrudan açılan temiz bir kopya oluşturur.",
            anchor="w",
            justify="left",
            wraplength=820,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).pack(fill="x", padx=16, pady=(0, 14))

        form = ctk.CTkFrame(p, fg_color=COLORS["bg_card"], corner_radius=12, border_width=1, border_color=COLORS["border"])
        form.pack(fill="x", padx=16, pady=(0, 12))
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            form,
            text="Mevcut PDF Parolası:",
            anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).grid(row=0, column=0, sticky="w", padx=(14, 10), pady=14)

        self.entry_decrypt_pw = ctk.CTkEntry(
            form,
            height=34,
            corner_radius=8,
            show="•",
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            placeholder_text="Açılış parolası varsa girin (yalnızca izin kısıtlıysa boş bırakabilirsiniz)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry_decrypt_pw.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=14)

        self.var_show_dec_pw = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            form,
            text="Parolayı görünür yap",
            variable=self.var_show_dec_pw,
            command=lambda: self.entry_decrypt_pw.configure(show="" if self.var_show_dec_pw.get() else "•"),
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).grid(row=1, column=1, sticky="w", padx=(0, 14), pady=(0, 12))

    def _toggle_enc_pw_visibility(self):
        ch = "" if self.var_show_enc_pw.get() else "•"
        for ent in (self.entry_user_pw, self.entry_user_pw2, self.entry_owner_pw):
            ent.configure(show=ch)

    def _on_mode_changed(self, value: str):
        self._mode = "decrypt" if "Kaldır" in value else "encrypt"
        self._sync_mode_panels()

    def set_mode(self, mode: str):
        self._mode = "decrypt" if mode == "decrypt" else "encrypt"
        self.mode_seg.set("🔓 Parola / Kısıtlama Kaldır" if self._mode == "decrypt" else "🔒 PDF Şifrele (AES-256)")
        self._sync_mode_panels()

    def _sync_mode_panels(self):
        if self._mode == "encrypt":
            self.decrypt_panel.pack_forget()
            self.encrypt_panel.pack(fill="both", expand=True)
            self.btn_action.configure(text="🔒 AES-256 ile Şifrele ve Kaydet")
        else:
            self.encrypt_panel.pack_forget()
            self.decrypt_panel.pack(fill="both", expand=True)
            self.btn_action.configure(text="🔓 Parolayı / Kısıtlamaları Kaldır ve Kaydet")

    def select_pdf_file(self):
        if self.is_working:
            return
        p = filedialog.askopenfilename(
            title="PDF Dosyası Seçin",
            filetypes=[("PDF Dosyaları", "*.pdf")],
            parent=self.window,
        )
        if p:
            self.load_pdf_from_path(p)

    def load_pdf_from_path(self, path: str, password: str | None = None) -> bool:
        if not path or not os.path.isfile(path) or self.is_working:
            return False
        pw = password or ""
        try:
            info = inspect_pdf_security(path, password=pw or None)
            if info["needs_pass"] and not info["authenticated"]:
                asked = prompt_pdf_password(
                    self.window,
                    os.path.basename(path),
                    validator=lambda cand: inspect_pdf_security(path, password=cand)["authenticated"],
                )
                if asked:
                    pw = asked
                    info = inspect_pdf_security(path, password=pw)
            self.selected_path = os.path.abspath(path)
            self._known_password = pw
            self.lbl_file.configure(text=os.path.basename(path), text_color=COLORS["text_main"])
            badge_col = COLORS["peach_accent"] if info["is_encrypted"] else COLORS["sage_text"]
            icon_p = "🔒" if info["is_encrypted"] else "🔓"
            self.lbl_sec_badge.configure(text=f"{icon_p} {info['summary']}", text_color=badge_col)
            if pw:
                self.entry_decrypt_pw.delete(0, "end")
                self.entry_decrypt_pw.insert(0, pw)
            if info["is_encrypted"]:
                self.set_mode("decrypt")
            else:
                self.set_mode("encrypt")
            self.set_status(f"Seçildi: {os.path.basename(path)} ({info['summary']})")
            return True
        except Exception as exc:
            messagebox.showerror("Hata", f"PDF incelenemedi:\n{exc}", parent=self.window)
            return False

    def run_active_action(self):
        if self.is_working:
            return
        if not self.selected_path or not os.path.isfile(self.selected_path):
            messagebox.showwarning("Uyarı", "Lütfen önce bir PDF dosyası seçin.", parent=self.window)
            return

        if self._mode == "encrypt":
            u1 = self.entry_user_pw.get()
            u2 = self.entry_user_pw2.get()
            own = self.entry_owner_pw.get()
            if u1 != u2:
                messagebox.showwarning("Parola Uyuşmazlığı", "Girilen açılış parolaları birbiriyle eşleşmiyor.", parent=self.window)
                return
            if not u1 and not own:
                messagebox.showwarning("Eksik Parola", "Lütfen en az bir Açılış Parolası veya İzin Parolası girin.", parent=self.window)
                return

            base = os.path.splitext(os.path.basename(self.selected_path))[0]
            out_path = filedialog.asksaveasfilename(
                title="Şifrelenmiş PDF'i Kaydet",
                defaultextension=".pdf",
                initialdir=os.path.dirname(self.selected_path),
                initialfile=f"{base}_sifreli.pdf",
                filetypes=[("PDF Dosyaları", "*.pdf")],
                parent=self.window,
            )
            if not out_path:
                return

            src_path = self.selected_path
            cur_pw = self._known_password or None
            perms_kw = {
                "allow_print": bool(self.var_perm_print.get()),
                "allow_copy": bool(self.var_perm_copy.get()),
                "allow_modify": bool(self.var_perm_modify.get()),
                "allow_annotate": bool(self.var_perm_annot.get()),
            }
            self.is_working = True
            self.btn_action.configure(state="disabled")
            self.set_status("PDF AES-256 ile şifreleniyor...")
            self.window.dispatcher.begin_work()

            def worker_enc():
                try:
                    res = encrypt_pdf_file(
                        src_path,
                        out_path,
                        user_password=u1,
                        owner_password=own,
                        current_password=cur_pw,
                        **perms_kw,
                    )
                    self.window.dispatcher.post(self._on_done, "encrypt", True, res, "")
                except Exception as exc:
                    self.window.dispatcher.post(self._on_done, "encrypt", False, {}, str(exc))
                finally:
                    self.window.dispatcher.post(self.window.dispatcher.end_work)

            threading.Thread(target=worker_enc, daemon=True).start()
        else:
            dec_pw = self.entry_decrypt_pw.get() or self._known_password
            base = os.path.splitext(os.path.basename(self.selected_path))[0]
            clean_base = base[:-8] if base.endswith("_sifreli") else f"{base}_sifresiz"
            out_path = filedialog.asksaveasfilename(
                title="Şifresi Kaldırılmış PDF'i Kaydet",
                defaultextension=".pdf",
                initialdir=os.path.dirname(self.selected_path),
                initialfile=f"{clean_base}.pdf",
                filetypes=[("PDF Dosyaları", "*.pdf")],
                parent=self.window,
            )
            if not out_path:
                return

            src_path = self.selected_path
            self.is_working = True
            self.btn_action.configure(state="disabled")
            self.set_status("PDF parolası ve kısıtlamaları kaldırılıyor...")
            self.window.dispatcher.begin_work()

            def worker_dec():
                try:
                    res = decrypt_pdf_file(src_path, out_path, password=dec_pw)
                    self.window.dispatcher.post(self._on_done, "decrypt", True, res, "")
                except Exception as exc:
                    self.window.dispatcher.post(self._on_done, "decrypt", False, {}, str(exc))
                finally:
                    self.window.dispatcher.post(self.window.dispatcher.end_work)

            threading.Thread(target=worker_dec, daemon=True).start()

    def _on_done(self, action: str, ok: bool, res: dict, err: str):
        if not self.window.winfo_exists():
            return
        self.is_working = False
        self.btn_action.configure(state="normal")
        if not ok:
            self.set_status("İşlem başarısız oldu.")
            messagebox.showerror("PDF Güvenlik Hatası", err, parent=self.window)
            return

        out_p = res.get("out_path", "")
        if action == "encrypt":
            self.set_status(f"✓ AES-256 şifreli PDF kaydedildi: {os.path.basename(out_p)}")
            messagebox.showinfo(
                "Şifreleme Tamamlandı",
                f"PDF belgesi AES-256 ile şifrelenerek kaydedildi!\n\nDosya:\n{out_p}",
                parent=self.window,
            )
        else:
            self.set_status(f"✓ Parola ve kısıtlamalar kaldırıldı: {os.path.basename(out_p)}")
            messagebox.showinfo(
                "Parola Kaldırıldı",
                f"PDF parolası ve tüm izin kısıtlamaları kaldırıldı!\n\nDosya:\n{out_p}",
                parent=self.window,
            )
