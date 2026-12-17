"""Paylaşılan arayüz bileşenleri (birleşik akıllı tooltip ve güvenli UI iş dağıtıcısı)."""

import logging
import queue
import threading
import tkinter as tk
import tkinter.font as tkfont

from pdf_editor.config.theme import COLORS, FONT_FAMILY

_logger = logging.getLogger(__name__)
_deferred_tk_cleanups: queue.SimpleQueue = queue.SimpleQueue()
_tk_guard_lock = threading.Lock()
_tk_guard_installed = False


def _cleanup_tk_variable(tk_obj, name, cmds):
    if tk_obj is not None:
        if name and tk_obj.getboolean(tk_obj.call("info", "exists", name)):
            tk_obj.globalunsetvar(name)
        if cmds:
            for cmd in cmds:
                tk_obj.deletecommand(cmd)


def _drain_deferred_tk_cleanups():
    """Arka plan thread'lerinde GC'ye yakalanan Tcl nesnelerini ana thread'de güvenle temizler."""
    if threading.current_thread() is not threading.main_thread():
        return
    while True:
        try:
            fn = _deferred_tk_cleanups.get_nowait()
        except queue.Empty:
            break
        try:
            fn()
        except Exception:
            pass


def install_tkinter_thread_safe_cleanup():
    """Arka plan thread'lerinde çalışan GC'nin Tcl çağrısı yapıp kilitlenmesini önler."""
    global _tk_guard_installed
    with _tk_guard_lock:
        if _tk_guard_installed:
            return
        _tk_guard_installed = True

        orig_font_del = tkfont.Font.__del__
        orig_var_del = tk.Variable.__del__
        orig_img_del = tk.Image.__del__

        def safe_font_del(self):
            if threading.current_thread() is threading.main_thread():
                return orig_font_del(self)
            try:
                if getattr(self, "delete_font", False):
                    call_fn = getattr(self, "_call", None)
                    name = getattr(self, "name", None)
                    self.delete_font = False
                    if call_fn is not None and name:
                        _deferred_tk_cleanups.put(lambda c=call_fn, n=name: c("font", "delete", n))
            except Exception:
                pass

        def safe_var_del(self):
            if threading.current_thread() is threading.main_thread():
                return orig_var_del(self)
            try:
                tk_obj = getattr(self, "_tk", None)
                name = getattr(self, "_name", None)
                cmds = getattr(self, "_tclCommands", None)
                self._tk = None
                self._tclCommands = None
                if tk_obj is not None:
                    _deferred_tk_cleanups.put(lambda t=tk_obj, n=name, c=cmds: _cleanup_tk_variable(t, n, c))
            except Exception:
                pass

        def safe_img_del(self):
            if threading.current_thread() is threading.main_thread():
                return orig_img_del(self)
            try:
                name = getattr(self, "name", None)
                tk_obj = getattr(self, "tk", None)
                self.name = None
                if name and tk_obj is not None:
                    _deferred_tk_cleanups.put(lambda t=tk_obj, n=name: t.call("image", "delete", n))
            except Exception:
                pass

        tkfont.Font.__del__ = safe_font_del
        tk.Variable.__del__ = safe_var_del
        tk.Image.__del__ = safe_img_del

        try:
            from PIL import ImageTk

            for img_cls in (ImageTk.PhotoImage, ImageTk.BitmapImage):
                orig_pil_del = img_cls.__del__
                mangled_attr = f"_{img_cls.__name__}__photo"

                def _make_safe_pil_del(orig_fn, attr_name):
                    def safe_pil_del(self):
                        if threading.current_thread() is threading.main_thread():
                            return orig_fn(self)
                        try:
                            photo = getattr(self, attr_name, None)
                            name = getattr(photo, "name", None)
                            tk_obj = getattr(photo, "tk", None)
                            if photo is not None:
                                photo.name = None
                            if name and tk_obj is not None:
                                _deferred_tk_cleanups.put(lambda t=tk_obj, n=name: t.call("image", "delete", n))
                        except Exception:
                            pass
                    return safe_pil_del

                img_cls.__del__ = _make_safe_pil_del(orig_pil_del, mangled_attr)
        except Exception:
            pass


class UiDispatcher:
    """Arka plan iş parçacıklarından Tkinter ana iş parçacığına güvenli çağrı ileticisi."""

    def __init__(self, widget):
        install_tkinter_thread_safe_cleanup()
        self.widget = widget
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._polling: bool = False
        self._stopped: bool = False
        self._after_id: str | None = None
        self._active_workers: int = 0

    def begin_work(self):
        if self._stopped:
            return
        _drain_deferred_tk_cleanups()
        self._active_workers += 1
        if not self._polling:
            self._polling = True
            self._schedule_poll()

    def end_work(self):
        self._active_workers = max(0, self._active_workers - 1)

    def post(self, fn, *args):
        if self._stopped:
            return
        self._queue.put((fn, args))

    def stop(self):
        self._stopped = True
        self._active_workers = 0
        self._polling = False
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        _drain_deferred_tk_cleanups()

    def _schedule_poll(self):
        if self._stopped:
            self._polling = False
            return
        try:
            if self.widget.winfo_exists():
                self._after_id = self.widget.after(20, self._drain)
        except Exception:
            self._polling = False

    def _drain(self):
        self._after_id = None
        if self._stopped:
            self._polling = False
            return
        try:
            if not self.widget.winfo_exists():
                self._polling = False
                return
            _drain_deferred_tk_cleanups()
            # UI donmasını önlemek için tek turda en fazla 80 callback / 35 ms bütçe harca
            import time as _time
            deadline = _time.monotonic() + 0.035
            count = 0
            while count < 80:
                try:
                    fn, args = self._queue.get_nowait()
                except queue.Empty:
                    break
                count += 1
                try:
                    fn(*args)
                except Exception:
                    _logger.exception("UiDispatcher callback hatası")
                if count >= 8 and _time.monotonic() >= deadline:
                    break
        finally:
            if not self._stopped and (self._active_workers > 0 or not self._queue.empty()):
                self._schedule_poll()
            else:
                self._polling = False


class ModernTooltip:
    """Fare konumu takipli, gecikmeli açılan ve ekran sınırlarına taşmayan ortak ipucu (tooltip) bileşeni."""

    def __init__(self, widget, text: str, position: str = "bottom", delay_ms: int = 320):
        self.widget = widget
        self.text = text
        self.position = position
        self.delay_ms = max(0, int(delay_ms))
        self.tip_window: tk.Toplevel | None = None
        self._open_job: str | None = None
        self._check_job: str | None = None

        self.widget.bind("<Enter>", self._on_enter, add="+")
        self.widget.bind("<Leave>", self._on_leave, add="+")
        self.widget.bind("<ButtonPress>", self._on_leave, add="+")
        self.widget.bind("<Destroy>", self._on_destroy, add="+")

    def _cancel_open_job(self):
        if self._open_job is not None:
            try:
                self.widget.after_cancel(self._open_job)
            except Exception:
                pass
            self._open_job = None

    def _on_enter(self, _event=None):
        if not self.text:
            return
        self._cancel_open_job()
        if self.tip_window is not None:
            return
        if self.delay_ms == 0:
            self._delayed_open()
        else:
            try:
                self._open_job = self.widget.after(self.delay_ms, self._delayed_open)
            except Exception:
                self._open_job = None

    def _delayed_open(self):
        self._open_job = None
        try:
            if not self.widget.winfo_exists():
                return
            ptr_x = self.widget.winfo_pointerx()
            ptr_y = self.widget.winfo_pointery()
            rx = self.widget.winfo_rootx()
            ry = self.widget.winfo_rooty()
            rw = self.widget.winfo_width()
            rh = self.widget.winfo_height()
            if not (rx <= ptr_x <= rx + rw and ry <= ptr_y <= ry + rh):
                return
        except Exception:
            return
        self._show()
        self._start_pos_check()

    def _on_leave(self, _event=None):
        self._cancel_open_job()
        self._stop_pos_check()
        self._hide()

    def _on_destroy(self, _event=None):
        self._cancel_open_job()
        self._stop_pos_check()
        self._hide()

    def _show(self):
        if self.tip_window is not None:
            return
        try:
            rx = self.widget.winfo_rootx()
            ry = self.widget.winfo_rooty()
            rw = self.widget.winfo_width()
            rh = self.widget.winfo_height()
            screen_w = self.widget.winfo_screenwidth()
        except Exception:
            return

        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.attributes("-topmost", True)
        tw.configure(bg=COLORS["text_main"])

        lbl = tk.Label(
            tw,
            text=f" {self.text} ",
            font=(FONT_FAMILY, 9),
            bg=COLORS["text_main"],
            fg="#FFFFFF",
            justify="center",
        )
        lbl.pack(padx=5, pady=2)

        tw.update_idletasks()
        tip_w = tw.winfo_reqwidth()
        tip_h = tw.winfo_reqheight()

        x = (rx + rw // 2) - (tip_w // 2)
        x = max(6, min(x, screen_w - tip_w - 6))
        y = (ry - tip_h - 6) if self.position == "top" else (ry + rh + 6)
        tw.wm_geometry(f"+{x}+{y}")

    def _hide(self):
        if self.tip_window is not None:
            try:
                self.tip_window.destroy()
            except Exception:
                pass
            self.tip_window = None

    def _start_pos_check(self):
        self._stop_pos_check()
        self._check_mouse_loop()

    def _stop_pos_check(self):
        if self._check_job is not None:
            try:
                self.widget.after_cancel(self._check_job)
            except Exception:
                pass
            self._check_job = None

    def _check_mouse_loop(self):
        try:
            if not self.widget.winfo_exists():
                self._hide()
                self._check_job = None
                return
            ptr_x = self.widget.winfo_pointerx()
            ptr_y = self.widget.winfo_pointery()
            rx = self.widget.winfo_rootx()
            ry = self.widget.winfo_rooty()
            rw = self.widget.winfo_width()
            rh = self.widget.winfo_height()
            if not (rx <= ptr_x <= rx + rw and ry <= ptr_y <= ry + rh):
                self._hide()
                self._check_job = None
                return
            self._check_job = self.widget.after(100, self._check_mouse_loop)
        except Exception:
            self._check_job = None
            self._hide()


# Geriye dönük uyumluluk için takma ad
RobustTooltip = ModernTooltip
