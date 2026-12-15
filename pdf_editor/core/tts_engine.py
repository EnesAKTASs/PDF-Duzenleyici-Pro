"""Windows yerleşik WinRT / SAPI sesli okuma motoru (Oynat, Duraklat, Sürdür, Hız, Cümle Takibi)."""

from __future__ import annotations

import atexit
import base64
import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable

from pdf_editor.core.text_selection import _has_word_gap

_SENTENCE_SPLIT_RE = re.compile(r"[^.!?\n]+(?:[.!?]+[\"”’\)\]]*|\n+|$)")

_PS_TTS_DAEMON = r"""
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[Console]::InputEncoding = $utf8NoBom
[Console]::OutputEncoding = $utf8NoBom

$useWinRT = $true
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType=WindowsRuntime]
    $null = [Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType=WindowsRuntime]
    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]
    $mSynth = $asTaskGeneric.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
    $mLoad  = $asTaskGeneric.MakeGenericMethod([uint32])
    $synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
} catch {
    $useWinRT = $false
    Add-Type -AssemblyName System.Speech
    $sapi = New-Object System.Speech.Synthesis.SpeechSynthesizer
}

while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    $line = $line.Trim()
    if (-not $line) { continue }
    if ($line -eq "__EXIT__") { break }
    try {
        $req = $line | ConvertFrom-Json
        if ($req.cmd -eq "voices") {
            $list = @()
            if ($useWinRT) {
                foreach ($v in [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices) {
                    $list += @{ id = $v.Id; name = $v.DisplayName; lang = $v.Language }
                }
            } else {
                foreach ($iv in $sapi.GetInstalledVoices()) {
                    $vi = $iv.VoiceInfo
                    $list += @{ id = $vi.Name; name = $vi.Name; lang = $vi.Culture.Name }
                }
            }
            [Console]::Out.WriteLine((ConvertTo-Json -InputObject @{ ok = $true; voices = $list } -Compress))
            [Console]::Out.Flush()
            continue
        }

        $outWav = [string]$req.wav
        $txt = [string]$req.text
        $vid = [string]$req.voice_id
        $rate = [double]$req.rate
        if ($rate -lt 0.5) { $rate = 0.5 }
        if ($rate -gt 2.5) { $rate = 2.5 }

        if ($useWinRT) {
            if ($vid) {
                $match = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Id -eq $vid -or $_.DisplayName -eq $vid } | Select-Object -First 1
                if ($match) { $synth.Voice = $match }
            }
            try { $synth.Options.SpeakingRate = $rate } catch {}
            $op = $synth.SynthesizeTextToStreamAsync($txt)
            $t1 = $mSynth.Invoke($null, @($op))
            $t1.Wait(-1) | Out-Null
            $stream = $t1.Result
            $sz = [uint32]$stream.Size
            $inp = $stream.GetInputStreamAt(0)
            $dr = New-Object Windows.Storage.Streams.DataReader($inp)
            $t2 = $mLoad.Invoke($null, @($dr.LoadAsync($sz)))
            $t2.Wait(-1) | Out-Null
            $bytes = New-Object byte[] $sz
            $dr.ReadBytes($bytes)
            [System.IO.File]::WriteAllBytes($outWav, $bytes)
            $dr.Dispose(); $inp.Dispose(); $stream.Dispose()
        } else {
            if ($vid) {
                try { $sapi.SelectVoice($vid) } catch {}
            }
            $sapi.Rate = [int][Math]::Max(-10, [Math]::Min(10, ($rate - 1.0) * 6.0))
            $sapi.SetOutputToWaveFile($outWav)
            $sapi.Speak($txt)
            $sapi.SetOutputToNull()
        }
        [Console]::Out.WriteLine((ConvertTo-Json -InputObject @{ ok = $true; wav = $outWav } -Compress))
        [Console]::Out.Flush()
    } catch {
        [Console]::Out.WriteLine((ConvertTo-Json -InputObject @{ ok = $false; error = $_.Exception.Message } -Compress))
        [Console]::Out.Flush()
    }
}
"""


class _WinMMPlayer:
    """Win32 winmm.dll mciSendStringW ile oynat/duraklat/sürdür/durdur WAV denetleyicisi."""

    def __init__(self, alias: str = "pdfpro_tts_ch"):
        self.alias = alias
        self._winmm = ctypes.windll.winmm if sys.platform == "win32" else None
        self._lock = threading.Lock()
        self._opened = False

    def _mci(self, cmd: str) -> tuple[int, str]:
        if self._winmm is None:
            return 0, ""
        buf = ctypes.create_unicode_buffer(256)
        err = self._winmm.mciSendStringW(cmd, buf, 255, 0)
        return int(err), buf.value

    def open_and_play(self, wav_path: str) -> bool:
        with self._lock:
            self._close_unlocked()
            err, _ = self._mci(f'open "{wav_path}" type waveaudio alias {self.alias}')
            if err != 0:
                return False
            self._opened = True
            err2, _ = self._mci(f"play {self.alias}")
            return err2 == 0

    def pause(self):
        with self._lock:
            if self._opened:
                self._mci(f"pause {self.alias}")

    def resume(self):
        with self._lock:
            if self._opened:
                self._mci(f"resume {self.alias}")

    def mode(self) -> str:
        with self._lock:
            if not self._opened:
                return "stopped"
            err, val = self._mci(f"status {self.alias} mode")
            if err != 0:
                return "stopped"
            return (val or "").strip().lower()

    def stop_and_close(self):
        with self._lock:
            self._close_unlocked()

    def _close_unlocked(self):
        if self._opened:
            self._mci(f"stop {self.alias}")
            self._mci(f"close {self.alias}")
            self._opened = False


def split_page_sentences(chars: list, start_lo: int = 0) -> list[dict]:
    """
    Sayfadaki karakter listesinden (`chars`) kelime boşluklarını ve satır sonlarını koruyarak
    cümle sınırlarını çıkarır; kapsayıcı (inclusive) `(lo, hi)` indeksleriyle döndürür.
    """
    if not chars or start_lo >= len(chars):
        return []

    str_parts: list[str] = []
    str_to_char: list[int] = []
    prev_char = None
    for c_idx in range(max(0, int(start_lo)), len(chars)):
        cur_char = chars[c_idx]
        if isinstance(cur_char, dict):
            ch = str(cur_char.get("c", " "))
        else:
            ch = str(cur_char[4])
            if prev_char is not None:
                if cur_char[5] != prev_char[5]:
                    str_parts.append(" ")
                    str_to_char.append(c_idx)
                elif _has_word_gap(prev_char, cur_char, factor=0.22):
                    if not (str_parts and str_parts[-1].endswith(" ")) and ch != " ":
                        str_parts.append(" ")
                        str_to_char.append(c_idx)
            prev_char = cur_char
        str_parts.append(ch)
        str_to_char.append(c_idx)

    full_txt = "".join(str_parts)
    if not full_txt:
        return []

    out: list[dict] = []
    for m in _SENTENCE_SPLIT_RE.finditer(full_txt):
        s_lo, s_hi = m.span()
        while s_lo < s_hi and full_txt[s_lo].isspace():
            s_lo += 1
        while s_hi > s_lo and full_txt[s_hi - 1].isspace():
            s_hi -= 1
        if s_hi <= s_lo:
            continue
        clean = re.sub(r"\s+", " ", full_txt[s_lo:s_hi]).strip()
        if len(clean) < 2 and not any(c.isalnum() for c in clean):
            continue
        c_lo = str_to_char[s_lo]
        c_hi = str_to_char[s_hi - 1]
        if c_hi >= c_lo:
            out.append({"lo": c_lo, "hi": c_hi, "text": clean})
    return out


class WindowsTTSEngine:
    """Kalıcı Windows PowerShell WinRT/SAPI sentezleyicisi + WinMM oynatma yöneticisi."""

    def __init__(self):
        self._proc_lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._player = _WinMMPlayer()
        self._ctrl_lock = threading.Lock()
        self._session_gen = 0
        self._paused = False
        self._stopped = True
        self._rate = 1.0
        self._voice_id = ""
        self._voices_cache: list[dict] | None = None
        self._play_thread: threading.Thread | None = None
        self._items: list[dict] = []
        self._cur_idx = 0
        self._jump_event = threading.Event()
        self._next_idx_req: int | None = None
        self._tmp_dir = tempfile.mkdtemp(prefix="pdfpro_tts_")

    def _ensure_daemon(self):
        with self._proc_lock:
            if self._proc is not None and self._proc.poll() is None:
                return
            if sys.platform != "win32":
                raise RuntimeError("Windows yerleşik sesli okuma yalnızca Windows üzerinde kullanılabilir.")
            no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            encoded_cmd = base64.b64encode(_PS_TTS_DAEMON.encode("utf-16-le")).decode("ascii")
            self._proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-InputFormat", "None", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded_cmd],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=no_win,
            )

    def _rpc(self, payload: dict) -> dict:
        with self._proc_lock:
            self._ensure_daemon()
            proc = self._proc
            if proc is None or proc.stdin is None or proc.stdout is None:
                raise RuntimeError("Ses sentezleyici başlatılamadı.")
            proc.stdin.write(json.dumps(payload, ensure_ascii=True) + "\n")
            proc.stdin.flush()
            resp_line = proc.stdout.readline()
            if not resp_line:
                raise RuntimeError("Windows ses sentezleyici yanıt vermedi.")
            data = json.loads(resp_line.strip())
            if not data.get("ok"):
                raise RuntimeError(data.get("error") or "Ses sentezleme hatası.")
            return data

    def list_voices(self) -> list[dict]:
        if self._voices_cache is not None:
            return list(self._voices_cache)
        try:
            res = self._rpc({"cmd": "voices"})
            voices = list(res.get("voices") or [])
            # Türkçe sesleri listenin en üstüne koy
            voices.sort(key=lambda v: (0 if str(v.get("lang", "")).lower().startswith("tr") else 1, str(v.get("name", ""))))
            self._voices_cache = voices
            return list(voices)
        except Exception:
            return []

    def synthesize_to_wav(self, text: str, wav_path: str, *, voice_id: str = "", rate: float = 1.0) -> str:
        self._rpc({
            "cmd": "speak",
            "text": text,
            "wav": wav_path,
            "voice_id": voice_id or self._voice_id,
            "rate": float(rate),
        })
        return wav_path

    @property
    def is_playing(self) -> bool:
        return not self._stopped

    @property
    def is_paused(self) -> bool:
        return self._paused and not self._stopped

    def speak_queue(
        self,
        items: list[dict],
        *,
        voice_id: str = "",
        rate: float = 1.0,
        on_item: Callable[[int, dict], None] | None = None,
        on_done: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ):
        """
        Cümle kuyruğunu (her eleman: {'page_idx', 'lo', 'hi', 'text'}) arka planda sırayla okur.
        """
        self.stop()
        with self._ctrl_lock:
            self._session_gen += 1
            gen = self._session_gen
            self._items = list(items)
            self._cur_idx = 0
            self._stopped = False
            self._paused = False
            self._voice_id = voice_id
            self._rate = max(0.5, min(2.0, float(rate)))
            self._next_idx_req = None
            self._jump_event.clear()

        def _worker():
            wav_seq = 0
            idx = 0
            try:
                while idx < len(self._items):
                    if self._stopped or self._session_gen != gen:
                        return
                    if self._next_idx_req is not None:
                        idx = max(0, min(len(self._items) - 1, self._next_idx_req))
                        self._next_idx_req = None
                    self._cur_idx = idx
                    item = self._items[idx]
                    if on_item is not None:
                        on_item(idx, item)

                    wav_seq += 1
                    wav_p = os.path.join(self._tmp_dir, f"utt_{gen}_{wav_seq % 4}.wav")
                    self.synthesize_to_wav(item["text"], wav_p, voice_id=self._voice_id, rate=self._rate)

                    if self._stopped or self._session_gen != gen:
                        return
                    while self._paused and not self._stopped and self._session_gen == gen:
                        time.sleep(0.05)
                    if self._stopped or self._session_gen != gen:
                        return

                    if not self._player.open_and_play(wav_p):
                        raise RuntimeError("Windows ses cihazı başlatılamadı.")

                    while not self._stopped and self._session_gen == gen:
                        if self._jump_event.is_set():
                            self._jump_event.clear()
                            self._player.stop_and_close()
                            break
                        if self._paused:
                            time.sleep(0.06)
                            continue
                        if self._player.mode() == "stopped":
                            break
                        time.sleep(0.06)
                    else:
                        self._player.stop_and_close()
                        return

                    if self._next_idx_req is not None:
                        continue
                    idx += 1

                if not self._stopped and self._session_gen == gen:
                    self._stopped = True
                    if on_done is not None:
                        on_done()
            except Exception as exc:
                if not self._stopped and self._session_gen == gen:
                    self._stopped = True
                    if on_error is not None:
                        on_error(str(exc))

        self._play_thread = threading.Thread(target=_worker, name="pdfpro-tts", daemon=True)
        self._play_thread.start()

    def pause(self):
        self._paused = True
        self._player.pause()

    def resume(self):
        self._paused = False
        self._player.resume()

    def set_rate(self, rate: float):
        self._rate = max(0.5, min(2.0, float(rate)))

    def set_voice(self, voice_id: str):
        self._voice_id = voice_id or ""

    def skip_delta(self, delta: int):
        if self._stopped or not self._items:
            return
        self._next_idx_req = max(0, min(len(self._items) - 1, self._cur_idx + delta))
        self._paused = False
        self._jump_event.set()

    def stop(self):
        with self._ctrl_lock:
            self._session_gen += 1
            self._stopped = True
            self._paused = False
            self._jump_event.set()
        self._player.stop_and_close()

    def shutdown(self):
        self.stop()
        acquired = self._proc_lock.acquire(timeout=1.5)
        try:
            proc = self._proc
            self._proc = None
        finally:
            if acquired:
                self._proc_lock.release()
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.write("__EXIT__\n")
                    proc.stdin.flush()
            except Exception:
                pass
            try:
                proc.terminate()
            except Exception:
                pass


_GLOBAL_TTS: WindowsTTSEngine | None = None


def get_tts_engine() -> WindowsTTSEngine:
    global _GLOBAL_TTS
    if _GLOBAL_TTS is None:
        _GLOBAL_TTS = WindowsTTSEngine()
        atexit.register(_GLOBAL_TTS.shutdown)
    return _GLOBAL_TTS
