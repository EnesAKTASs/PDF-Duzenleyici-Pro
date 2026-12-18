"""Uzaktan Güncelleme Denetleme ve Tek Tıkla İndirme/Uygulama Penceresi."""

from collections.abc import Callable
import os
import re
import threading
from tkinter import messagebox
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY, get_resource_path
from pdf_editor.config.version import (
    APP_VERSION,
    BUILTIN_EXE_VERSION,
    get_active_overlay_dir,
    parse_version_tuple,
)
from pdf_editor.services.updater import (
    RemoteUpdaterService,
    UpdateCheckResult,
    UpdateConfigManager,
    format_release_history_text,
    load_local_changelog,
    merge_release_histories,
)
from pdf_editor.ui.widgets import UiDispatcher


def _fmt_bytes(num_bytes: int) -> str:
    if num_bytes <= 0:
        return ""
    if num_bytes < 1024 * 1024:
        return f"{max(1, num_bytes // 1024)} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


class RemoteUpdateDialog(ctk.CTkToplevel):
    """GitHub / uzak sunucu üzerinden yeni güncellemeleri denetleyen ve tek tıkla kuran pencere."""

    def __init__(
        self,
        master,
        updater_service: RemoteUpdaterService,
        on_restart_requested: Callable[[str, str], None],
        on_update_found_badge: Callable[[UpdateCheckResult | None], None] | None = None,
        initial_result: UpdateCheckResult | None = None,
    ):
        super().__init__(master)
        self.updater = updater_service
        self.config_mgr: UpdateConfigManager = updater_service.config
        self.on_restart_requested = on_restart_requested
        self.on_update_found_badge = on_update_found_badge

        self.title("Uzaktan Güncelleme Merkezi — PDF Düzenleyici Pro")
        self.geometry("650x570")
        self.minsize(560, 490)
        self.configure(fg_color=COLORS["bg_main"])
        self.transient(master)

        try:
            ico_p = get_resource_path(os.path.join("pdf_editor", "assets", "app_logo.ico"))
            if os.path.isfile(ico_p):
                self.after(200, lambda p=ico_p: self.iconbitmap(p) if self.winfo_exists() else None)
        except Exception:
            pass

        self.dispatcher = UiDispatcher(self)
        self._busy: bool = False
        self._cancel_event: threading.Event | None = None
        self.latest_result: UpdateCheckResult | None = initial_result
        self._active_view: str = "status"
        self._status_notes_text: str = ""

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if initial_result is not None:
            self._apply_check_result_to_ui(initial_result)
        elif self.config_mgr.has_configured_source():
            self.after(120, self.start_check)

    def _build_ui(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=18, pady=14)

        # 1. Üst Bilgi Kartı
        head_card = ctk.CTkFrame(
            wrap,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        head_card.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            head_card,
            text="Uzaktan Uygulama Güncelleme",
            font=ctk.CTkFont(family=FONT_FAMILY, size=16, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=14, pady=(10, 2))

        overlay_active = get_active_overlay_dir() is not None
        ver_sub = (
            f"Kurulu Sürüm: v{APP_VERSION}  •  Uzaktan Güncelleme Katmanı Aktif (Taban EXE: v{BUILTIN_EXE_VERSION})"
            if overlay_active
            else f"Kurulu Sürüm: v{APP_VERSION}"
        )
        ctk.CTkLabel(
            head_card,
            text=ver_sub,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color="#059669" if overlay_active else COLORS["text_muted"],
        ).pack(anchor="w", padx=14, pady=(0, 10))

        # 2. Durum, İlerleme ve Sürüm Notları Kartı
        status_card = ctk.CTkFrame(
            wrap,
            corner_radius=12,
            fg_color=COLORS["bg_surface"],
            border_width=1,
            border_color=COLORS["border"],
        )
        status_card.pack(fill="both", expand=True, pady=(0, 10))

        self.lbl_status = ctk.CTkLabel(
            status_card,
            text="Güncellemeleri denetlemek için aşağıdaki butona tıklayın.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=COLORS["text_main"],
            wraplength=580,
            justify="left",
        )
        self.lbl_status.pack(anchor="w", padx=14, pady=(10, 6))

        self.progress = ctk.CTkProgressBar(
            status_card,
            height=10,
            corner_radius=5,
            fg_color=COLORS["sand_bg"],
            progress_color="#059669",
        )
        self.progress.set(0.0)
        self.progress.pack(fill="x", padx=14, pady=(0, 8))

        view_hdr = ctk.CTkFrame(status_card, fg_color="transparent")
        view_hdr.pack(fill="x", padx=14, pady=(0, 6))
        self.lbl_notes_caption = ctk.CTkLabel(
            view_hdr,
            text="Sürüm Notları & Değişiklik Günlüğü:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_muted"],
        )
        self.lbl_notes_caption.pack(side="left")

        self._view_seg = ctk.CTkSegmentedButton(
            view_hdr,
            values=["Güncelleme Durumu", "📜 Sürüm Geçmişi"],
            command=self._on_view_seg_select,
            height=26,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=COLORS["tab_bg"],
            selected_color=COLORS["peach_bg"],
            selected_hover_color=COLORS["peach_hover"],
            unselected_color=COLORS["tab_bg"],
            unselected_hover_color=COLORS["tab_hover"],
            text_color=COLORS["text_main"],
        )
        self._view_seg.set("Güncelleme Durumu")
        self._view_seg.pack(side="right")

        self.notes_box = ctk.CTkTextbox(
            status_card,
            height=165,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            border_width=1,
            border_color=COLORS["border"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=COLORS["text_main"],
            wrap="word",
        )
        self.notes_box.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        self._setup_textbox_tags()
        self._set_notes_text(
            "Yeni bir özellik geliştirildiğinde tekrar 75 MB kurulum EXE'si göndermenize gerek kalmaz.\n"
            "Yayınlanan ~350 KB'lık hızlı güncelleme paketi saniyeler içinde indirilir ve mevcut kurulu uygulamaya uygulanır.\n\n"
            "💡 Tüm geçmiş sürümlerde (v2.2.0 → v" + APP_VERSION + ") neler değiştiğini görmek için yukarıdaki '📜 Sürüm Geçmişi' sekmesine tıklayın."
        )

        # 3. Güncelleme Kaynağı (GitHub Repo / URL) Ayarı
        src_card = ctk.CTkFrame(
            wrap,
            corner_radius=12,
            fg_color=COLORS["bg_card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        src_card.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            src_card,
            text="Güncelleme Kaynağı (GitHub Deposu veya Manifest Adresi):",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=12, pady=(8, 4))

        src_row = ctk.CTkFrame(src_card, fg_color="transparent")
        src_row.pack(fill="x", padx=12, pady=(0, 6))

        self.entry_source = ctk.CTkEntry(
            src_row,
            height=32,
            corner_radius=7,
            placeholder_text="Örn: kullaniciadi/pdf-duzenleyici-pro veya https://.../update_manifest.json",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
        )
        self.entry_source.pack(side="left", fill="x", expand=True, padx=(0, 6))
        cur_src = self.config_mgr.display_source_string()
        if cur_src:
            self.entry_source.insert(0, cur_src)

        self.btn_save_src = ctk.CTkButton(
            src_row,
            text="Kaydet",
            command=self._on_save_source,
            width=76,
            height=32,
            corner_radius=7,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_save_src.pack(side="right")

        self.auto_var = ctk.BooleanVar(value=bool(self.config_mgr.data.get("auto_check", True)))
        self.chk_auto = ctk.CTkCheckBox(
            src_card,
            text="Uygulama açılışında güncellemeleri arka planda otomatik denetle",
            variable=self.auto_var,
            command=self._on_toggle_auto_check,
            checkbox_width=18,
            checkbox_height=18,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
            fg_color="#059669",
            hover_color="#047857",
        )
        self.chk_auto.pack(anchor="w", padx=12, pady=(0, 8))

        # 4. Alt Aksiyon Çubuğu
        bot = ctk.CTkFrame(wrap, fg_color="transparent")
        bot.pack(fill="x")

        self.btn_check = ctk.CTkButton(
            bot,
            text="🔍 Güncellemeleri Denetle",
            command=self.start_check,
            width=180,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["peach_bg"],
            hover_color=COLORS["peach_hover"],
            border_width=1,
            border_color=COLORS["peach_border"],
            text_color=COLORS["peach_text"],
        )
        self.btn_check.pack(side="left")

        self.btn_close = ctk.CTkButton(
            bot,
            text="Kapat",
            command=self._on_close,
            width=82,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
        )
        self.btn_close.pack(side="right", padx=(6, 0))

        self.btn_install = ctk.CTkButton(
            bot,
            text="⬇ İndir ve Güncelle",
            command=self.start_download_and_apply,
            width=185,
            height=36,
            corner_radius=8,
            state="disabled",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color="#059669",
            hover_color="#047857",
            text_color="#FFFFFF",
        )
        self.btn_install.pack(side="right")

    def _setup_textbox_tags(self):
        tb = getattr(self.notes_box, "_textbox", None)
        if tb is None:
            return
        try:
            tb.tag_configure("ver_header", foreground="#1E3A8A")
            tb.tag_configure("ver_current", foreground="#047857")
            tb.tag_configure("ver_new", foreground="#C2410C")
            tb.tag_configure("ver_sep", foreground="#94A3B8")
            tb.tag_configure("ver_hint", foreground="#475569")
        except Exception:
            pass

    def _render_textbox_content(self, content: str):
        self.notes_box.configure(state="normal")
        self.notes_box.delete("1.0", "end")
        self.notes_box.insert("1.0", content)

        tb = getattr(self.notes_box, "_textbox", None)
        if tb is not None:
            try:
                for idx, line in enumerate(content.splitlines(), start=1):
                    if line.startswith("─"):
                        tb.tag_add("ver_sep", f"{idx}.0", f"{idx}.end")
                    elif line.startswith("💡") or line.startswith("📜"):
                        tb.tag_add("ver_hint", f"{idx}.0", f"{idx}.end")
                    elif re.match(r"^v\d+\.\d+", line):
                        tb.tag_add("ver_header", f"{idx}.0", f"{idx}.end")
                        if "[Kurulu Sürüm" in line:
                            c0 = line.find("[")
                            if c0 >= 0:
                                tb.tag_add("ver_current", f"{idx}.{c0}", f"{idx}.end")
                        elif "[Yeni Sürüm" in line:
                            c0 = line.find("[")
                            if c0 >= 0:
                                tb.tag_add("ver_new", f"{idx}.{c0}", f"{idx}.end")
            except Exception:
                pass
        self.notes_box.configure(state="disabled")

    def _set_notes_text(self, content: str):
        self._status_notes_text = content
        if self._active_view == "status":
            self._render_textbox_content(content)

    def get_release_history(self) -> list[dict]:
        """Uzak sunucudan gelen sürüm geçmişi ile yerel sürüm geçmişini birleştirip döndürür."""
        res = self.latest_result
        return merge_release_histories(
            res.release_history if res is not None else None,
            load_local_changelog(),
            remote_version=res.remote_version if res is not None else "",
            remote_notes=res.release_notes if res is not None else "",
            remote_date=res.published_at if res is not None else "",
        )

    def _refresh_history_view(self):
        rem_ver = self.latest_result.remote_version if self.latest_result is not None else ""
        hist_text = format_release_history_text(
            self.get_release_history(),
            current_version=APP_VERSION,
            remote_version=rem_ver,
        )
        self._render_textbox_content(hist_text)

    def _on_view_seg_select(self, value: str):
        if "Geçmişi" in (value or ""):
            self.show_history_tab()
        else:
            self.show_status_tab()

    def show_history_tab(self):
        """Tüm sürümlerde yapılan değişiklikleri kronolojik olarak gösterir."""
        self._active_view = "history"
        try:
            self._view_seg.set("📜 Sürüm Geçmişi")
        except Exception:
            pass
        self.lbl_notes_caption.configure(text="Tüm Sürümler ve Değişiklik Geçmişi (En Yeniden Eskiye):")
        self._refresh_history_view()

    def show_status_tab(self):
        """Güncel kontrol durumu ve son sürüm özetini gösterir."""
        self._active_view = "status"
        try:
            self._view_seg.set("Güncelleme Durumu")
        except Exception:
            pass
        self.lbl_notes_caption.configure(text="Sürüm Notları & Değişiklik Günlüğü:")
        self._render_textbox_content(self._status_notes_text)

    def _on_toggle_auto_check(self):
        self.config_mgr.save(auto_check=bool(self.auto_var.get()))

    def _on_save_source(self):
        if self._busy:
            return
        raw = self.entry_source.get().strip()
        self.config_mgr.save(source_input=raw, auto_check=bool(self.auto_var.get()))
        self.lbl_status.configure(text="✓ Güncelleme kaynağı kaydedildi. Denetleniyor...", text_color="#059669")
        self.start_check()

    def start_check(self):
        if self._busy:
            return
        # Kullanıcı kutuya yeni kaynak yazıp 'Kaydet'e basmadan doğrudan 'Denetle'ye bastıysa da kaydet
        entered = self.entry_source.get().strip()
        if entered != self.config_mgr.display_source_string():
            self.config_mgr.save(source_input=entered, auto_check=bool(self.auto_var.get()))

        self._busy = True
        self.btn_check.configure(state="disabled")
        self.btn_install.configure(state="disabled")
        self.progress.set(0.18)
        self.lbl_status.configure(text="🔄 Uzak sunucudan güncellemeler denetleniyor...", text_color=COLORS["text_main"])
        if self._active_view == "history":
            self._refresh_history_view()
        self.dispatcher.begin_work()

        def _worker():
            try:
                res = self.updater.check_for_updates(timeout=12.0)
                self.dispatcher.post(self._on_check_success, res)
            except Exception as err:
                self.dispatcher.post(self._on_check_error, str(err))
            finally:
                self.dispatcher.post(self.dispatcher.end_work)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_check_success(self, res: UpdateCheckResult):
        self._busy = False
        if not self.winfo_exists():
            return
        self.btn_check.configure(state="normal")
        self.latest_result = res
        if self.on_update_found_badge is not None:
            self.on_update_found_badge(res if res.has_update else None)
        self._apply_check_result_to_ui(res)

    def _apply_check_result_to_ui(self, res: UpdateCheckResult):
        self.latest_result = res
        hist = self.get_release_history()
        if res.has_update:
            self.progress.set(1.0)
            sz_str = _fmt_bytes(res.size_bytes)
            kind_str = "Hızlı Güncelleme Paketi" if res.delivery_kind == "patch_zip" else "Tam Kurulum Paketi"
            meta_suffix = f" ({kind_str}" + (f" • {sz_str})" if sz_str else ")")
            self.lbl_status.configure(
                text=f"🎉 Yeni sürüm mevcut: v{res.remote_version}{meta_suffix}",
                text_color="#C2410C",
            )
            notes_header = f"v{res.remote_version} — Yeni Sürüm Notları  [Yeni Sürüm]"
            if res.published_at:
                notes_header += f"\nTarih: {res.published_at}"
            if res.source_label:
                notes_header += f"  |  Kaynak: {res.source_label}"
            rem_entry = next((e for e in hist if parse_version_tuple(e["version"]) == parse_version_tuple(res.remote_version)), None)
            if rem_entry and rem_entry.get("highlights"):
                body = "\n".join(f"  • {hl}" for hl in rem_entry["highlights"])
            else:
                body = res.release_notes or "Bu sürüm için yeni geliştirmeler ve iyileştirmeler hazır."
            tip = "\n\n📜 Geçmişteki tüm sürümleri ve değişiklikleri görmek için yukarıdan '📜 Sürüm Geçmişi' sekmesine geçebilirsiniz."
            self._set_notes_text(f"{notes_header}\n{'─' * 52}\n{body}{tip}")
            self.btn_install.configure(state="normal", text=f"⬇ v{res.remote_version} İndir ve Uygula")
        else:
            self.progress.set(1.0)
            self.lbl_status.configure(
                text=f"✓ Uygulamanız güncel (Kurulu: v{res.current_version}).",
                text_color="#059669",
            )
            info_lines = [f"v{res.remote_version} — Kurulu ve Güncel Sürüm  [Kurulu Sürüm]"]
            if res.published_at:
                info_lines.append(f"Tarih: {res.published_at}")
            if res.source_label:
                info_lines.append(f"Kaynak: {res.source_label}")
            info_lines.append("─" * 52)
            cur_entry = next((e for e in hist if parse_version_tuple(e["version"]) == parse_version_tuple(res.current_version)), None)
            if cur_entry and cur_entry.get("highlights"):
                info_lines.append(f"{cur_entry['title']}:")
                info_lines.extend(f"  • {hl}" for hl in cur_entry["highlights"])
            elif res.release_notes:
                info_lines.append(res.release_notes)
            info_lines.append("\n📜 Önceki tüm sürümlerde (v2.2.0 → v" + res.current_version + ") neler değiştiğini görmek için yukarıdan '📜 Sürüm Geçmişi' sekmesini açın.")
            self._set_notes_text("\n".join(info_lines))
            self.btn_install.configure(state="disabled", text="⬇ İndir ve Güncelle")
        if self._active_view == "history":
            self._refresh_history_view()

    def _on_check_error(self, err_msg: str):
        self._busy = False
        if not self.winfo_exists():
            return
        self.btn_check.configure(state="normal")
        self.progress.set(0.0)
        self.lbl_status.configure(text="⚠ Güncelleme denetimi tamamlanamadı.", text_color="#B91C1C")
        self._set_notes_text(err_msg)

    def start_download_and_apply(self):
        if self._busy or self.latest_result is None or not self.latest_result.has_update:
            return
        info = self.latest_result
        self._busy = True
        cancel_ev = threading.Event()
        self._cancel_event = cancel_ev
        self.btn_check.configure(state="disabled")
        self.btn_install.configure(state="disabled")
        self.btn_save_src.configure(state="disabled")
        self.progress.set(0.05)
        self.lbl_status.configure(text=f"⬇ v{info.remote_version} indiriliyor...", text_color=COLORS["text_main"])
        self.dispatcher.begin_work()

        def _prog(frac: float, msg: str):
            self.dispatcher.post(self._on_download_progress, frac, msg)

        def _worker():
            try:
                apply_kind, target_path = self.updater.download_and_apply_update(
                    info,
                    progress_cb=_prog,
                    cancel_event=cancel_ev,
                )
                self.dispatcher.post(self._on_apply_ready, apply_kind, target_path, info.remote_version)
            except Exception as err:
                self.dispatcher.post(self._on_apply_error, str(err))
            finally:
                self.dispatcher.post(self.dispatcher.end_work)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_download_progress(self, frac: float, msg: str):
        if not self.winfo_exists():
            return
        self.progress.set(max(0.02, min(1.0, float(frac))))
        self.lbl_status.configure(text=msg)

    def _on_apply_ready(self, apply_kind: str, target_path: str, new_ver: str):
        self._busy = False
        self._cancel_event = None
        if not self.winfo_exists():
            return
        self.progress.set(1.0)
        self.lbl_status.configure(
            text=f"✓ v{new_ver} kuruldu! Uygulama yeni sürümle yeniden başlatılıyor...",
            text_color="#059669",
        )
        ok = messagebox.askyesno(
            "Güncelleme Hazır",
            f"PDF Düzenleyici Pro v{new_ver} başarıyla indirildi ve doğrulandı.\n\n"
            "Yeni sürümün devreye girmesi için uygulama şimdi yeniden başlatılsın mı?",
            parent=self,
        )
        if ok:
            self.dispatcher.stop()
            self.destroy()
            self.on_restart_requested(apply_kind, target_path)
        else:
            self.btn_check.configure(state="normal")
            self.btn_save_src.configure(state="normal")
            self.lbl_status.configure(
                text=f"✓ v{new_ver} hazır (Uygulamayı kapatıp açtığınızda otomatik devreye girecektir).",
                text_color="#059669",
            )

    def _on_apply_error(self, err_msg: str):
        self._busy = False
        self._cancel_event = None
        if not self.winfo_exists():
            return
        self.btn_check.configure(state="normal")
        self.btn_install.configure(state="normal")
        self.btn_save_src.configure(state="normal")
        self.progress.set(0.0)
        self.lbl_status.configure(text="⚠ Güncelleme uygulanırken hata oluştu.", text_color="#B91C1C")
        messagebox.showerror("Güncelleme Hatası", err_msg, parent=self)

    def _on_close(self):
        if self._cancel_event is not None:
            self._cancel_event.set()
        self.dispatcher.stop()
        self.destroy()
