"""Windows Tek Örnek (Single-Instance) IPC motoru — çift tıklanan PDF'leri açık pencerede yeni sekmede açar."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import secrets
import socket
import sys
import tempfile
import threading
from typing import Callable

_logger = logging.getLogger(__name__)

DEFAULT_IPC_DIR = os.path.join(os.path.expanduser("~"), ".pdf_reader_pro")
DEFAULT_LOCK_PATH = os.path.join(DEFAULT_IPC_DIR, "single_instance.json")


def _read_lock_info(lock_path: str) -> dict | None:
    if not os.path.isfile(lock_path):
        return None
    try:
        with open(lock_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("port"), int) and isinstance(data.get("token"), str):
            return data
    except Exception:
        return None
    return None


def try_notify_existing_instance(
    pdf_path: str | None = None,
    *,
    lock_path: str = DEFAULT_LOCK_PATH,
    timeout: float = 0.65,
) -> bool:
    """
    Çalışan bir PDF Düzenleyici Pro örneği varsa ona dosya yolunu (veya öne getirme sinyalini)
    iletir ve True döndürür. Çalışan örnek yoksa veya yanıt vermiyorsa False döndürür.
    """
    info = _read_lock_info(lock_path)
    if not info:
        return False

    port = int(info["port"])
    token = str(info["token"])
    if not (1024 <= port <= 65535) or not token:
        return False

    if sys.platform == "win32":
        try:
            pid_val = int(info.get("pid") or 0)
            if pid_val > 0:
                ctypes.windll.user32.AllowSetForegroundWindow(pid_val)
        except Exception:
            pass

    payload = json.dumps(
        {
            "token": token,
            "cmd": "open" if pdf_path else "focus",
            "path": os.path.abspath(pdf_path) if pdf_path else "",
        },
        ensure_ascii=True,
    ).encode("utf-8") + b"\n"

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(payload)
            resp = b""
            while b"\n" not in resp and len(resp) < 256:
                chunk = sock.recv(128)
                if not chunk:
                    break
                resp += chunk
            return resp.strip() == b"OK"
    except Exception:
        return False


class SingleInstanceServer:
    """
    Yalnızca yerel makineden (127.0.0.1) rastgele oturum belirteciyle doğrulanmış
    'open' / 'focus' komutlarını kabul eden hafif arka plan IPC dinleyicisi.
    """

    def __init__(
        self,
        on_message: Callable[[str, str], None],
        *,
        lock_path: str = DEFAULT_LOCK_PATH,
    ):
        self._on_message = on_message
        self.lock_path = lock_path
        self._token = secrets.token_hex(16)
        self._sock: socket.socket | None = None
        self._port: int = 0
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return self._port

    def start(self) -> bool:
        if self._sock is not None:
            return True
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", 0))
            srv.listen(8)
            srv.settimeout(0.5)
            self._port = int(srv.getsockname()[1])
            self._sock = srv
            self._write_lock_file()
            self._stop_ev.clear()
            self._thread = threading.Thread(target=self._accept_loop, name="pdfpro-ipc", daemon=True)
            self._thread.start()
            return True
        except Exception:
            _logger.exception("SingleInstanceServer başlatılamadı")
            self.stop()
            return False

    def _write_lock_file(self):
        parent = os.path.dirname(os.path.abspath(self.lock_path))
        os.makedirs(parent, exist_ok=True)
        payload = {"port": self._port, "token": self._token, "pid": os.getpid()}
        fd, tmp_p = tempfile.mkstemp(prefix=".ipc_", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            os.replace(tmp_p, self.lock_path)
        except Exception:
            _logger.warning("IPC kilit dosyası yazılamadı: %s", self.lock_path, exc_info=True)
            try:
                if os.path.exists(tmp_p):
                    os.remove(tmp_p)
            except Exception:
                pass

    def _accept_loop(self):
        while not self._stop_ev.is_set():
            srv = self._sock
            if srv is None:
                break
            try:
                conn, _addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                with conn:
                    conn.settimeout(1.0)
                    raw = b""
                    while b"\n" not in raw and len(raw) < 16384:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        raw += chunk
                    msg = json.loads(raw.decode("utf-8", errors="replace").strip() or "{}")
                    if not isinstance(msg, dict) or msg.get("token") != self._token:
                        conn.sendall(b"DENY\n")
                        continue
                    cmd = str(msg.get("cmd") or "focus")
                    path = str(msg.get("path") or "")
                    conn.sendall(b"OK\n")
                    try:
                        self._on_message(cmd, path)
                    except Exception:
                        pass
            except Exception:
                continue

    def stop(self):
        self._stop_ev.set()
        srv = self._sock
        self._sock = None
        if srv is not None:
            try:
                srv.close()
            except Exception:
                pass
        th = self._thread
        self._thread = None
        if th is not None and th.is_alive() and th is not threading.current_thread():
            try:
                th.join(timeout=0.8)
            except Exception:
                pass
        # Yalnızca kendi oluşturduğumuz kilit dosyasını temizle
        try:
            cur = _read_lock_info(self.lock_path)
            if cur and cur.get("token") == self._token and os.path.exists(self.lock_path):
                os.remove(self.lock_path)
        except Exception:
            pass
