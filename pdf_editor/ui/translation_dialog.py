"""Hibrit Yapay Zekâ Çeviri Ayarları iletişim penceresi (API Key, Base URL, Model ve Ollama seçimi)."""

import threading
import time
import tkinter as tk
import customtkinter as ctk

from pdf_editor.config.theme import COLORS, FONT_FAMILY
from pdf_editor.services.translator import (
    COMPAT_URL_PRESETS,
    TRANSLATION_DIRECTIONS,
    TRANSLATION_DOMAINS,
    TRANSLATOR_PROVIDERS,
    HybridTranslatorService,
    TranslationConfigManager,
    fetch_available_models,
    normalize_provider_base_url,
)
from pdf_editor.ui.widgets import UiDispatcher


class TranslationSettingsDialog(ctk.CTkToplevel):
    """İstenen yapay zekâ sağlayıcısının API anahtarını, modelini ve Ollama ayarlarını yapılandırır."""

    def __init__(self, master, config_manager: TranslationConfigManager, on_saved=None):
        super().__init__(master)
        self.config_manager = config_manager
        self._on_saved = on_saved
        self._ui = UiDispatcher(self)
        self._service = HybridTranslatorService()
        self._show_key = False
        self._model_aliases: dict[str, str] = {}
        self._draft_cache: dict[str, dict[str, str]] = {
            pid: config_manager.get_provider_config(pid) for pid in TRANSLATOR_PROVIDERS
        }
        self._current_pid: str = config_manager.active_provider

        self.title("Yapay Zekâ Çeviri Ayarları")
        self.geometry("580x640")
        self.minsize(540, 580)
        self.configure(fg_color=COLORS["bg_main"])
        self.transient(master)
        self.grab_set()

        self._label_to_pid = {info["label"]: pid for pid, info in TRANSLATOR_PROVIDERS.items()}
        self._pid_to_label = {pid: info["label"] for pid, info in TRANSLATOR_PROVIDERS.items()}

        self._build_ui()
        self._load_provider_fields(self._current_pid)
        self._center_over_master(master)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _center_over_master(self, master):
        self.update_idletasks()
        try:
            mx = master.winfo_rootx() + max(0, (master.winfo_width() - self.winfo_width()) // 2)
            my = master.winfo_rooty() + max(0, (master.winfo_height() - self.winfo_height()) // 2)
            self.geometry(f"+{mx}+{my}")
        except Exception:
            pass

    def _build_ui(self):
        pad = {"padx": 18}

        hdr = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=0, border_width=1, border_color=COLORS["border"])
        hdr.pack(fill="x")
        ctk.CTkLabel(
            hdr,
            text="Hibrit Yapay Zekâ Çeviri Ayarları",
            font=ctk.CTkFont(family=FONT_FAMILY, size=16, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", padx=18, pady=(12, 2))
        ctk.CTkLabel(
            hdr,
            text="Bulut LLM API anahtarınızı yükleyin veya yerel Ollama ile tamamen ücretsiz çevrimdışı kullanın.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", padx=18, pady=(0, 10))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, pady=(10, 6))

        # Sağlayıcı seçimi
        ctk.CTkLabel(
            body,
            text="Yapay Zekâ Sağlayıcısı:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w", **pad)

        self.provider_var = ctk.StringVar(value=self._pid_to_label[self._current_pid])
        self.provider_menu = ctk.CTkOptionMenu(
            body,
            values=list(self._label_to_pid.keys()),
            variable=self.provider_var,
            height=34,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["peach_bg"],
            button_hover_color=COLORS["peach_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            command=self._on_provider_changed,
        )
        self.provider_menu.pack(fill="x", pady=(4, 4), **pad)

        self.lbl_hint = ctk.CTkLabel(
            body,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
            anchor="w",
            wraplength=510,
            justify="left",
        )
        self.lbl_hint.pack(fill="x", pady=(0, 8), **pad)

        # OpenAI-uyumlu hızlı preset satırı (dinamik görünür)
        self.compat_preset_frame = ctk.CTkFrame(body, fg_color="transparent")
        ctk.CTkLabel(
            self.compat_preset_frame,
            text="Hızlı Servis:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 6))
        for name, purl, pmodel in COMPAT_URL_PRESETS:
            ctk.CTkButton(
                self.compat_preset_frame,
                text=name,
                width=76,
                height=24,
                corner_radius=6,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                fg_color=COLORS["sand_bg"],
                hover_color=COLORS["sand_hover"],
                border_width=1,
                border_color=COLORS["sand_border"],
                text_color=COLORS["sand_text"],
                command=lambda u=purl, m=pmodel: self._apply_compat_preset(u, m),
            ).pack(side="left", padx=2)

        # API Key
        self.lbl_api_key_title = ctk.CTkLabel(
            body,
            text="API Anahtarı:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_api_key_title.pack(anchor="w", **pad)

        key_row = ctk.CTkFrame(body, fg_color="transparent")
        key_row.pack(fill="x", pady=(4, 8), **pad)

        self.api_key_var = tk.StringVar(value="")
        self.entry_api_key = ctk.CTkEntry(
            key_row,
            textvariable=self.api_key_var,
            height=34,
            corner_radius=8,
            show="•",
            placeholder_text="API anahtarınızı buraya yapıştırın...",
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.entry_api_key.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_toggle_key = ctk.CTkButton(
            key_row,
            text="Göster",
            width=66,
            height=34,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            command=self._toggle_key_visibility,
        )
        self.btn_toggle_key.pack(side="right")

        # Base URL (yalnızca Özel OpenAI-Uyumlu ve Ollama modlarında gösterilir;
        # Gemini/OpenAI/Claude resmi endpoint kullanır ki web konsol URL'si girilip bozulmasın)
        self.base_url_section = ctk.CTkFrame(body, fg_color="transparent")

        url_hdr = ctk.CTkFrame(self.base_url_section, fg_color="transparent")
        url_hdr.pack(fill="x")
        ctk.CTkLabel(
            url_hdr,
            text="API / Sunucu Adresi (Base URL):",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(side="left")

        ctk.CTkButton(
            url_hdr,
            text="Varsayılana Sıfırla",
            width=108,
            height=22,
            corner_radius=6,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            command=lambda: self.base_url_var.set(TRANSLATOR_PROVIDERS[self._current_pid]["default_url"]),
        ).pack(side="right")

        self.base_url_var = tk.StringVar(value="")
        self.entry_base_url = ctk.CTkEntry(
            self.base_url_section,
            textvariable=self.base_url_var,
            height=32,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        )
        self.entry_base_url.pack(fill="x", pady=(4, 0))

        # Model seçimi (tamamen serbest giriş + tüm sağlayıcılarda canlı model çekme)
        self.lbl_model_title = ctk.CTkLabel(
            body,
            text="Model Adı / ID (zorunlu liste değil — istediğiniz güncel modeli elle yazın veya çekin):",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        )
        self.lbl_model_title.pack(anchor="w", **pad)

        model_row = ctk.CTkFrame(body, fg_color="transparent")
        model_row.pack(fill="x", pady=(4, 2), **pad)

        self.model_var = ctk.StringVar(value="")
        self.combo_model = ctk.CTkComboBox(
            model_row,
            values=TRANSLATOR_PROVIDERS[self._current_pid]["models"],
            variable=self.model_var,
            height=32,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            border_color=COLORS["sand_border"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        )
        self.combo_model.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_fetch_models = ctk.CTkButton(
            model_row,
            text="Güncel Modelleri Çek",
            width=142,
            height=32,
            corner_radius=8,
            fg_color="#EEF4FF",
            hover_color="#DCE8FF",
            border_width=1,
            border_color="#BFDBFE",
            text_color="#1E3A8A",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            command=self._fetch_live_models_async,
        )
        self.btn_fetch_models.pack(side="right")

        ctk.CTkLabel(
            body,
            text="İstediğiniz yeni çıkan modelin adını kutuya doğrudan yazabilirsiniz; liste sadece örnek/hızlı seçim içindir.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", pady=(0, 8), **pad)

        # Çeviri yönü + Alan & Üslup yan yana
        lang_domain_row = ctk.CTkFrame(body, fg_color="transparent")
        lang_domain_row.pack(fill="x", pady=(0, 10), **pad)

        col_dir = ctk.CTkFrame(lang_domain_row, fg_color="transparent")
        col_dir.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkLabel(
            col_dir,
            text="Çeviri Yönü (Kaynak → Hedef):",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w")
        self.direction_var = ctk.StringVar(
            value=self.config_manager.data.get("direction", TRANSLATION_DIRECTIONS[0])
        )
        ctk.CTkOptionMenu(
            col_dir,
            values=TRANSLATION_DIRECTIONS,
            variable=self.direction_var,
            height=32,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        ).pack(fill="x", pady=(4, 0))

        col_dom = ctk.CTkFrame(lang_domain_row, fg_color="transparent")
        col_dom.pack(side="left", fill="x", expand=True, padx=(6, 0))
        ctk.CTkLabel(
            col_dom,
            text="Çeviri Alanı & Üslubu:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            text_color=COLORS["text_main"],
        ).pack(anchor="w")
        self.domain_var = ctk.StringVar(value=self.config_manager.data["domain"])
        ctk.CTkOptionMenu(
            col_dom,
            values=TRANSLATION_DOMAINS,
            variable=self.domain_var,
            height=32,
            corner_radius=8,
            fg_color=COLORS["input_bg"],
            button_color=COLORS["sand_bg"],
            button_hover_color=COLORS["sand_hover"],
            text_color=COLORS["text_main"],
            dropdown_fg_color=COLORS["bg_surface"],
            dropdown_text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        ).pack(fill="x", pady=(4, 0))

        self.auto_translate_var = tk.BooleanVar(value=bool(self.config_manager.data.get("auto_translate", False)))
        ctk.CTkCheckBox(
            body,
            text="Metin seçildiğinde anlık çeviri balonunu otomatik aç (kapalıysa Ctrl+T / Çevir butonu açar)",
            variable=self.auto_translate_var,
            fg_color=COLORS["peach_accent"],
            hover_color=COLORS["peach_hover"],
            text_color=COLORS["text_main"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
        ).pack(anchor="w", pady=(0, 8), **pad)

        self.lbl_test_status = ctk.CTkLabel(
            body,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=COLORS["text_muted"],
            anchor="w",
            wraplength=510,
            justify="left",
        )
        self.lbl_test_status.pack(fill="x", pady=(2, 4), **pad)

        # Alt butonlar
        footer = ctk.CTkFrame(self, fg_color=COLORS["bg_card"], corner_radius=0, border_width=1, border_color=COLORS["border"])
        footer.pack(fill="x", side="bottom")

        self.btn_test = ctk.CTkButton(
            footer,
            text="Bağlantıyı Test Et",
            command=self._run_connection_test,
            width=136,
            height=34,
            corner_radius=8,
            fg_color="#EEF4FF",
            hover_color="#DCE8FF",
            border_width=1,
            border_color="#BFDBFE",
            text_color="#1E3A8A",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        )
        self.btn_test.pack(side="left", padx=(18, 8), pady=12)

        ctk.CTkButton(
            footer,
            text="Kaydet",
            command=self._save_and_close,
            width=104,
            height=34,
            corner_radius=8,
            fg_color=COLORS["sage_bg"],
            hover_color=COLORS["sage_hover"],
            border_width=1,
            border_color=COLORS["sage_border"],
            text_color=COLORS["sage_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
        ).pack(side="right", padx=(6, 18), pady=12)

        ctk.CTkButton(
            footer,
            text="İptal",
            command=self._on_close,
            width=84,
            height=34,
            corner_radius=8,
            fg_color=COLORS["sand_bg"],
            hover_color=COLORS["sand_hover"],
            border_width=1,
            border_color=COLORS["sand_border"],
            text_color=COLORS["sand_text"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
        ).pack(side="right", padx=6, pady=12)

    def _stash_current_draft(self):
        self._draft_cache[self._current_pid] = {
            "api_key": self.api_key_var.get().strip(),
            "base_url": self.base_url_var.get().strip(),
            "model": self.model_var.get().strip(),
        }

    def _load_provider_fields(self, pid: str):
        info = TRANSLATOR_PROVIDERS[pid]
        cfg = self._draft_cache.get(pid) or self.config_manager.get_provider_config(pid)

        self.lbl_hint.configure(text=info["hint"])
        self.api_key_var.set(cfg.get("api_key", ""))
        self.base_url_var.set(normalize_provider_base_url(pid, cfg.get("base_url", "")))
        self.combo_model.configure(values=info["models"])
        self.model_var.set(cfg.get("model") or info["models"][0])

        if info["requires_key"]:
            self.entry_api_key.configure(state="normal", placeholder_text="API anahtarınızı buraya yapıştırın...")
            self.btn_toggle_key.configure(state="normal")
        else:
            self.api_key_var.set("")
            self.entry_api_key.configure(state="disabled", placeholder_text="Ollama yerel çalışır — API anahtarı gerekmez")
            self.btn_toggle_key.configure(state="disabled")

        if pid == "openai_compat":
            if not self.compat_preset_frame.winfo_manager():
                self.compat_preset_frame.pack(fill="x", before=self.lbl_api_key_title, padx=18, pady=(0, 8))
        elif self.compat_preset_frame.winfo_manager():
            self.compat_preset_frame.pack_forget()

        if pid in ("openai_compat", "ollama"):
            if not self.base_url_section.winfo_manager():
                self.base_url_section.pack(fill="x", before=self.lbl_model_title, padx=18, pady=(0, 8))
        elif self.base_url_section.winfo_manager():
            self.base_url_section.pack_forget()

    def _on_provider_changed(self, chosen_label: str):
        self._stash_current_draft()
        new_pid = self._label_to_pid.get(chosen_label, "gemini")
        self._current_pid = new_pid
        self._model_aliases.clear()
        self.lbl_test_status.configure(text="", text_color=COLORS["text_muted"])
        self._load_provider_fields(new_pid)

    def _apply_compat_preset(self, base_url: str, model: str):
        self.base_url_var.set(base_url)
        self.model_var.set(model)
        self.entry_api_key.focus_set()

    def _toggle_key_visibility(self):
        self._show_key = not self._show_key
        self.entry_api_key.configure(show="" if self._show_key else "•")
        self.btn_toggle_key.configure(text="Gizle" if self._show_key else "Göster")

    def _resolve_typed_model(self) -> str:
        raw_m = self.model_var.get().strip()
        if not raw_m:
            return TRANSLATOR_PROVIDERS[self._current_pid]["models"][0]
        return self._model_aliases.get(raw_m.lower(), raw_m)

    def _fetch_live_models_async(self):
        pid = self._current_pid
        base_url = self.base_url_var.get().strip() or TRANSLATOR_PROVIDERS[pid]["default_url"]
        api_key = self.api_key_var.get().strip()
        self.btn_fetch_models.configure(state="disabled")
        self.lbl_test_status.configure(text="Güncel modeller API'den çekiliyor...", text_color=COLORS["text_muted"])
        self._ui.begin_work()

        def worker():
            try:
                models, aliases = fetch_available_models(pid, base_url, api_key)
                if models:
                    self._ui.post(self._on_live_models_loaded, pid, models, aliases, None)
                else:
                    self._ui.post(self._on_live_models_loaded, pid, [], {}, "Sunucu boş model listesi döndürdü.")
            except Exception as exc:
                self._ui.post(self._on_live_models_loaded, pid, [], {}, str(exc))
            finally:
                self._ui.post(self._ui.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_live_models_loaded(self, pid: str, models: list[str], aliases: dict[str, str], err_msg: str | None):
        if not self.winfo_exists():
            return
        self.btn_fetch_models.configure(state="normal")
        if pid != self._current_pid:
            return
        if err_msg:
            self.lbl_test_status.configure(text=f"⚠ Model listesi alınamadı: {err_msg}", text_color=COLORS["rose_text"])
            return
        self._model_aliases = aliases
        self.combo_model.configure(values=models)
        cur = self.model_var.get().strip()
        if not cur:
            self.model_var.set(models[0])
        elif cur.lower() in aliases:
            self.model_var.set(aliases[cur.lower()])
        self.lbl_test_status.configure(
            text=f"✓ Hesabınız için {len(models)} güncel model çekildi; listeden seçebilir veya kendi model adınızı yazabilirsiniz.",
            text_color=COLORS["sage_text"],
        )

    def _run_connection_test(self):
        pid = self._current_pid
        resolved_model = self._resolve_typed_model()
        cfg = {
            "api_key": self.api_key_var.get().strip(),
            "base_url": self.base_url_var.get().strip() or TRANSLATOR_PROVIDERS[pid]["default_url"],
            "model": resolved_model,
        }
        self.btn_test.configure(state="disabled")
        self.lbl_test_status.configure(text="Bağlantı test ediliyor...", text_color=COLORS["text_muted"])
        self._ui.begin_work()

        def worker():
            t0 = time.perf_counter()
            try:
                res = self._service.stream_translate(
                    pid,
                    cfg,
                    system_prompt="Sen uzman bir İngilizce-Türkçe çevirmensin. Sadece çeviriyi tek cümlede döndür.",
                    user_prompt="Hello world",
                    temperature=0.1,
                    timeout=15.0,
                )
                ms = int((time.perf_counter() - t0) * 1000)
                self._ui.post(self._on_test_done, True, f"✓ Bağlantı başarılı ({ms} ms): {res[:80]}")
            except Exception as exc:
                self._ui.post(self._on_test_done, False, f"⚠ {exc}")
            finally:
                self._ui.post(self._ui.end_work)

        threading.Thread(target=worker, daemon=True).start()

    def _on_test_done(self, ok: bool, msg: str):
        if not self.winfo_exists():
            return
        self.btn_test.configure(state="normal")
        self.lbl_test_status.configure(
            text=msg,
            text_color=COLORS["sage_text"] if ok else COLORS["rose_text"],
        )

    def _save_and_close(self):
        self._stash_current_draft()
        for pid, draft in self._draft_cache.items():
            defaults = TRANSLATOR_PROVIDERS[pid]
            self.config_manager.data["providers"][pid] = {
                "api_key": draft.get("api_key", ""),
                "base_url": normalize_provider_base_url(pid, draft.get("base_url", "")),
                "model": draft.get("model") or defaults["models"][0],
            }
        self.config_manager.update_settings(
            active_provider=self._current_pid,
            api_key=self.api_key_var.get(),
            base_url=self.base_url_var.get(),
            model=self._resolve_typed_model(),
            domain=self.domain_var.get(),
            auto_translate=self.auto_translate_var.get(),
            direction=self.direction_var.get(),
        )
        if self._on_saved is not None:
            self._on_saved()
        self._on_close()

    def _on_close(self):
        self._ui.stop()
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
