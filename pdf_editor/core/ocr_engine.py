"""Windows 10/11 yerleşik WinRT OCR motoru (kalıcı sıcak arka plan sunucusu + hızlı TextWriter katmanı)."""

import atexit
import json
import os
import subprocess
import sys
import tempfile
import threading
from typing import Callable
import pymupdf

from pdf_editor.core.annotations import _pick_unicode_fontfile, mutate_page

_LANG_LABELS = {
    "tr": "Türkçe (tr)",
    "tr-TR": "Türkçe (tr-TR)",
    "en-US": "İngilizce (en-US)",
    "en-GB": "İngilizce Birleşik Krallık (en-GB)",
    "de-DE": "Almanca (de-DE)",
    "fr-FR": "Fransızca (fr-FR)",
    "es-ES": "İspanyolca (es-ES)",
    "it-IT": "İtalyanca (it-IT)",
    "ar-SA": "Arapça (ar-SA)",
    "ru-RU": "Rusça (ru-RU)",
}

_CACHED_OCR_LANGS: list[str] | None = None
_OCR_FONT_LOCK = threading.Lock()
_CACHED_OCR_FONT: pymupdf.Font | None = None

# Kalıcı (persistent) PowerShell WinRT OCR sunucusu:
# - WinRT derlemelerini ve OcrEngine nesnelerini yalnızca BİR KEZ yükler (sonraki çağrılarda 0 ms başlatma)
# - Çok sayfalı taramalarda CPU çekirdekleri üzerinde eşzamanlı (pipelined) RecognizeAsync çalıştırır
# - PowerShell 5.1'in yavaş ConvertTo-Json -Depth 5 yansıması yerine doğrudan StringBuilder + InvariantCulture kullanır
_PS_OCR_DAEMON = r"""
$ErrorActionPreference = "Stop"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[Console]::InputEncoding = $utf8NoBom
[Console]::OutputEncoding = $utf8NoBom

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation.UniversalApiContract, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation.UniversalApiContract, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

$mStorageFile = $asTaskGeneric.MakeGenericMethod([Windows.Storage.StorageFile])
$mStream      = $asTaskGeneric.MakeGenericMethod([Windows.Storage.Streams.IRandomAccessStream])
$mDecoder     = $asTaskGeneric.MakeGenericMethod([Windows.Graphics.Imaging.BitmapDecoder])
$mBitmap      = $asTaskGeneric.MakeGenericMethod([Windows.Graphics.Imaging.SoftwareBitmap])
$mOcrResult   = $asTaskGeneric.MakeGenericMethod([Windows.Media.Ocr.OcrResult])

function AwaitTyped($Method, $WinRtOp) {
    $netTask = $Method.Invoke($null, @($WinRtOp))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

function Escape-JsonText([string]$s) {
    if ([string]::IsNullOrEmpty($s)) { return "" }
    $sb = New-Object System.Text.StringBuilder($s.Length + 8)
    for ($i = 0; $i -lt $s.Length; $i++) {
        $ch = $s[$i]
        $code = [int][char]$ch
        if ($ch -eq '\') { [void]$sb.Append('\\') }
        elseif ($ch -eq '"') { [void]$sb.Append('\"') }
        elseif ($code -eq 10) { [void]$sb.Append('\n') }
        elseif ($code -eq 13) { [void]$sb.Append('\r') }
        elseif ($code -eq 9)  { [void]$sb.Append('\t') }
        elseif ($code -lt 32) { [void]$sb.AppendFormat('\u{0:x4}', $code) }
        else { [void]$sb.Append($ch) }
    }
    return $sb.ToString()
}

$inv = [System.Globalization.CultureInfo]::InvariantCulture
$enginePoolCache = @{}

function New-SingleOcrEngine([string]$Key) {
    $eng = $null
    if ($Key -ne "__default__") {
        try {
            $langObj = [Windows.Globalization.Language]::new($Key)
            if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($langObj)) {
                $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langObj)
            }
        } catch {}
    }
    if (-not $eng) {
        $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    }
    if (-not $eng) {
        $avail = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
        if ($avail -and $avail.Count -gt 0) {
            $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($avail[0])
        }
    }
    return $eng
}

function Get-CachedOcrEnginePool([string]$LangTag, [int]$PoolSize) {
    $key = if ([string]::IsNullOrWhiteSpace($LangTag)) { "__default__" } else { $LangTag.Trim() }
    if ($enginePoolCache.ContainsKey($key)) {
        return $enginePoolCache[$key]
    }
    $first = New-SingleOcrEngine $key
    if (-not $first) { return $null }
    $pool = New-Object System.Collections.Generic.List[object]
    $pool.Add($first)
    for ($k = 1; $k -lt $PoolSize; $k++) {
        $extra = New-SingleOcrEngine $key
        if ($extra) { $pool.Add($extra) }
    }
    $enginePoolCache[$key] = $pool
    return $pool
}

function Format-OcrItemJson($OcrRes, [int]$W, [int]$H) {
    $sb = New-Object System.Text.StringBuilder(4096)
    $fullLines = New-Object System.Collections.Generic.List[string]
    foreach ($ln in $OcrRes.Lines) {
        $fullLines.Add($ln.Text)
    }
    $joinedText = [string]::Join("`n", $fullLines)
    [void]$sb.Append('{"text":"')
    [void]$sb.Append((Escape-JsonText $joinedText))
    [void]$sb.Append('","width":')
    [void]$sb.Append($W.ToString($inv))
    [void]$sb.Append(',"height":')
    [void]$sb.Append($H.ToString($inv))
    [void]$sb.Append(',"lines":[')

    $firstLine = $true
    foreach ($ln in $OcrRes.Lines) {
        if (-not $firstLine) { [void]$sb.Append(',') }
        $firstLine = $false
        [void]$sb.Append('{"text":"')
        [void]$sb.Append((Escape-JsonText $ln.Text))
        [void]$sb.Append('","words":[')
        $firstWord = $true
        foreach ($wd in $ln.Words) {
            if (-not $firstWord) { [void]$sb.Append(',') }
            $firstWord = $false
            $r = $wd.BoundingRect
            [void]$sb.Append('{"text":"')
            [void]$sb.Append((Escape-JsonText $wd.Text))
            [void]$sb.Append('","x":')
            [void]$sb.Append(([math]::Round([double]$r.X, 2)).ToString("0.##", $inv))
            [void]$sb.Append(',"y":')
            [void]$sb.Append(([math]::Round([double]$r.Y, 2)).ToString("0.##", $inv))
            [void]$sb.Append(',"w":')
            [void]$sb.Append(([math]::Round([double]$r.Width, 2)).ToString("0.##", $inv))
            [void]$sb.Append(',"h":')
            [void]$sb.Append(([math]::Round([double]$r.Height, 2)).ToString("0.##", $inv))
            [void]$sb.Append('}')
        }
        [void]$sb.Append(']}')
    }
    [void]$sb.Append(']}')
    return $sb.ToString()
}

$availLangs = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag })
Write-Output ("READY:" + ($availLangs -join ","))
[Console]::Out.Flush()

$maxConc = [Math]::Min(4, [Math]::Max(1, [Environment]::ProcessorCount))

while ($true) {
    $reqLine = [Console]::In.ReadLine()
    if ($null -eq $reqLine) { break }
    $trimmed = $reqLine.Trim()
    if ([string]::IsNullOrEmpty($trimmed)) { continue }

    $req = $trimmed | ConvertFrom-Json
    if ($req.cmd -eq "quit") { break }
    if ($req.cmd -eq "ping") {
        Write-Output "PONG"
        [Console]::Out.Flush()
        continue
    }

    $pool = Get-CachedOcrEnginePool ([string]$req.lang) $maxConc
    if (-not $pool -or $pool.Count -eq 0) {
        Write-Output "ERR_NO_ENGINE"
        [Console]::Out.Flush()
        continue
    }
    $poolCount = $pool.Count

    $inFlight = New-Object System.Collections.Generic.Queue[object]
    $files = @($req.files)

    function Complete-FrontItem($Item) {
        try {
            if ($null -eq $Item.Task) {
                Write-Output ("OK:" + $Item.Idx + ':{"text":"","width":0,"height":0,"lines":[]}')
            } else {
                $Item.Task.Wait(-1) | Out-Null
                $res = $Item.Task.Result
                $jsonOut = Format-OcrItemJson $res $Item.W $Item.H
                Write-Output ("OK:" + $Item.Idx + ":" + $jsonOut)
            }
            [Console]::Out.Flush()
        } finally {
            if ($null -ne $Item.Bmp) { try { $Item.Bmp.Dispose() } catch {} }
            if ($null -ne $Item.Stream) { try { $Item.Stream.Dispose() } catch {} }
        }
    }

    $idx = 0
    try {
        foreach ($rawPath in $files) {
            $p = ([string]$rawPath).Trim()
            if ([string]::IsNullOrWhiteSpace($p) -or -not (Test-Path -LiteralPath $p)) {
                $inFlight.Enqueue(@{ Idx = $idx; Task = $null; Bmp = $null; Stream = $null; W = 0; H = 0 })
            } else {
                $stream = $null
                $bmp = $null
                try {
                    $slotEngine = $pool[$idx % $poolCount]
                    $file = AwaitTyped $mStorageFile ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p))
                    $stream = AwaitTyped $mStream ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read))
                    $decoder = AwaitTyped $mDecoder ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream))
                    $bmp = AwaitTyped $mBitmap ($decoder.GetSoftwareBitmapAsync())
                    $recTask = $mOcrResult.Invoke($null, @($slotEngine.RecognizeAsync($bmp)))
                    $inFlight.Enqueue(@{
                        Idx = $idx
                        Task = $recTask
                        Bmp = $bmp
                        Stream = $stream
                        W = [int]$bmp.PixelWidth
                        H = [int]$bmp.PixelHeight
                    })
                } catch {
                    if ($null -ne $bmp) { try { $bmp.Dispose() } catch {} }
                    if ($null -ne $stream) { try { $stream.Dispose() } catch {} }
                    throw
                }
            }
            while ($inFlight.Count -ge $poolCount) {
                $doneItem = $inFlight.Dequeue()
                Complete-FrontItem $doneItem
            }
            $idx++
        }
        while ($inFlight.Count -gt 0) {
            $doneItem = $inFlight.Dequeue()
            Complete-FrontItem $doneItem
        }
        Write-Output "BATCH_DONE"
        [Console]::Out.Flush()
    } catch {
        while ($inFlight.Count -gt 0) {
            $rem = $inFlight.Dequeue()
            if ($null -ne $rem.Bmp) { try { $rem.Bmp.Dispose() } catch {} }
            if ($null -ne $rem.Stream) { try { $rem.Stream.Dispose() } catch {} }
        }
        $errClean = ($_.Exception.Message -replace "[\r\n]+", " ")
        Write-Output ("ERR_RUNTIME:" + $errClean)
        [Console]::Out.Flush()
    }
}
"""


def _win_no_window_flag() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


class _WinRtOcrDaemon:
    """Arka planda hazır bekleyen, sıfır soğuk-başlatma gecikmeli WinRT OCR işlem yöneticisi."""

    def __init__(self):
        self._io_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._script_path: str | None = None
        self._langs: list[str] | None = None

    def _ensure_started_unlocked(self) -> list[str]:
        global _CACHED_OCR_LANGS
        with self._state_lock:
            if self._proc is not None and self._proc.poll() is None and self._langs is not None:
                return list(self._langs)
            self._kill_unlocked()

            fd, ps_path = tempfile.mkstemp(prefix="pdfpro_ocr_daemon_", suffix=".ps1")
            os.close(fd)
            with open(ps_path, "w", encoding="utf-8-sig") as f:
                f.write(_PS_OCR_DAEMON)
            self._script_path = ps_path

            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", ps_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=_win_no_window_flag(),
            )
            assert proc.stdout is not None
            ready_line = proc.stdout.readline().strip()
            if not ready_line.startswith("READY:"):
                err_txt = (proc.stderr.read() if proc.stderr else "").strip()
                try:
                    proc.kill()
                except Exception:
                    pass
                self._cleanup_script_unlocked()
                raise RuntimeError(f"Windows OCR servisi başlatılamadı: {err_txt or ready_line or 'Yanıt yok'}")

            raw_langs = ready_line[len("READY:") :].strip()
            langs = [x.strip() for x in raw_langs.split(",") if x.strip()] if raw_langs else []
            if "tr" in langs:
                langs = ["tr"] + [l for l in langs if l != "tr"]
            self._proc = proc
            self._langs = langs
            if _CACHED_OCR_LANGS is None:
                _CACHED_OCR_LANGS = list(langs)
            return list(langs)

    def _cleanup_script_unlocked(self):
        if self._script_path and os.path.isfile(self._script_path):
            try:
                os.remove(self._script_path)
            except Exception:
                pass
        self._script_path = None

    def _kill_unlocked(self):
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            if proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                proc.wait(timeout=1.0)
            except Exception:
                pass
        self._cleanup_script_unlocked()

    def shutdown(self):
        with self._state_lock:
            self._kill_unlocked()

    def get_languages(self, force_refresh: bool = False) -> list[str]:
        with self._io_lock:
            if force_refresh:
                with self._state_lock:
                    self._kill_unlocked()
            return self._ensure_started_unlocked()

    def run_batch(
        self,
        normalized_paths: list[str],
        lang_tag: str,
        progress_cb: Callable[[float, str], None] | None,
        cancel_event: threading.Event | None,
        blocking_acquire: bool = True,
    ) -> list[dict] | None:
        if not self._io_lock.acquire(blocking=blocking_acquire):
            return None
        total = len(normalized_paths)
        results: list[dict] = [{"text": "", "width": 0, "height": 0, "lines": []} for _ in range(total)]
        cancel_watcher_stop = threading.Event()
        try:
            self._ensure_started_unlocked()
            proc = self._proc
            assert proc is not None and proc.stdin is not None and proc.stdout is not None

            if cancel_event is not None:
                if cancel_event.is_set():
                    raise RuntimeError("OCR işlemi kullanıcı tarafından iptal edildi.")

                # İptal sinyali geldiği anda readline() bloklamasını anında kırmak için izleyici
                def _watch_cancel():
                    while not cancel_watcher_stop.wait(0.05):
                        if cancel_event.is_set():
                            with self._state_lock:
                                self._kill_unlocked()
                            break

                threading.Thread(target=_watch_cancel, daemon=True).start()

            payload = json.dumps(
                {"cmd": "ocr", "lang": lang_tag or "tr", "files": [os.path.abspath(p) for p in normalized_paths]},
                ensure_ascii=False,
            )
            proc.stdin.write(payload + "\n")
            proc.stdin.flush()

            done_count = 0
            while True:
                raw_line = proc.stdout.readline()
                if cancel_event is not None and cancel_event.is_set():
                    with self._state_lock:
                        self._kill_unlocked()
                    raise RuntimeError("OCR işlemi kullanıcı tarafından iptal edildi.")
                if not raw_line:
                    with self._state_lock:
                        self._kill_unlocked()
                    raise RuntimeError("Windows OCR arka plan servisi beklenmedik şekilde kapandı.")

                ln = raw_line.strip()
                if not ln:
                    continue
                if ln == "BATCH_DONE":
                    break
                if ln == "ERR_NO_ENGINE":
                    raise RuntimeError(
                        "Windows OCR dil paketi bulunamadı.\n"
                        "Windows Ayarları → Zaman ve Dil → Dil bölümünden Türkçe OCR dil paketini yükleyebilirsiniz."
                    )
                if ln.startswith("ERR_RUNTIME:"):
                    raise RuntimeError(f"Windows OCR hatası: {ln[len('ERR_RUNTIME:'):].strip()}")
                if ln.startswith("OK:"):
                    parts = ln.split(":", 2)
                    if len(parts) == 3:
                        idx = int(parts[1])
                        if 0 <= idx < total:
                            results[idx] = json.loads(parts[2])
                            done_count += 1
                            if progress_cb is not None:
                                progress_cb(done_count / total, f"OCR taranıyor: {done_count} / {total} sayfa...")
            return results
        finally:
            cancel_watcher_stop.set()
            self._io_lock.release()


_SHARED_DAEMON = _WinRtOcrDaemon()
atexit.register(_SHARED_DAEMON.shutdown)
_PREWARM_STARTED = False


def prewarm_ocr_daemon():
    """Uygulama açılışından hemen sonra arka planda sessizce WinRT OCR motorunu ısıtır (0 ms UI etkisi)."""
    global _PREWARM_STARTED
    if _PREWARM_STARTED or sys.platform != "win32":
        return
    _PREWARM_STARTED = True
    threading.Thread(target=lambda: get_available_ocr_languages(force_refresh=False), daemon=True).start()


def shutdown_ocr_daemon():
    """Uygulama kapanışında arka plan OCR sunucusunu temiz şekilde sonlandırır."""
    _SHARED_DAEMON.shutdown()


def format_ocr_lang_label(tag: str) -> str:
    return _LANG_LABELS.get(tag, tag or "Varsayılan")


def parse_ocr_lang_tag(label: str) -> str:
    txt = (label or "").strip()
    for tag, lbl in _LANG_LABELS.items():
        if lbl == txt or tag == txt:
            return tag
    if txt.endswith(")") and "(" in txt:
        return txt.rsplit("(", 1)[-1].rstrip(")").strip()
    return txt or "tr"


def get_cached_ocr_languages_fast() -> list[str] | None:
    """Önbellekte hazır OCR dilleri varsa bloklamadan döndürür; yoksa None verir."""
    return list(_CACHED_OCR_LANGS) if _CACHED_OCR_LANGS is not None else None


def get_available_ocr_languages(force_refresh: bool = False) -> list[str]:
    """Windows sisteminde kurulu WinRT OCR dil etiketlerini döndürür (kalıcı sunucu üzerinden önbellekli)."""
    global _CACHED_OCR_LANGS
    if _CACHED_OCR_LANGS is not None and not force_refresh:
        return list(_CACHED_OCR_LANGS)
    if sys.platform != "win32":
        _CACHED_OCR_LANGS = []
        return []
    try:
        langs = _SHARED_DAEMON.get_languages(force_refresh=force_refresh)
    except Exception:
        langs = []
    _CACHED_OCR_LANGS = list(langs)
    return list(langs)


def ocr_image_files(
    image_paths: list[str],
    lang_tag: str = "tr",
    progress_cb: Callable[[float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[dict]:
    """
    Verilen görsel dosyalarını sıcak bekleyen kalıcı WinRT OCR sunucusu ve eşzamanlı görev
    hattı üzerinden hızla tarar, satır/kelime koordinatlarıyla döndürür.
    """
    if sys.platform != "win32":
        raise RuntimeError("Windows yerleşik OCR yalnızca Windows 10/11 üzerinde desteklenir.")
    if not image_paths:
        return []

    with tempfile.TemporaryDirectory() as tmp:
        normalized_paths: list[str] = []
        for idx, src in enumerate(image_paths):
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("OCR işlemi kullanıcı tarafından iptal edildi.")
            ext = os.path.splitext(src)[1].lower()
            if ext in (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"):
                normalized_paths.append(src)
            else:
                from PIL import Image, ImageOps

                conv_png = os.path.join(tmp, f"norm_{idx}.png")
                with Image.open(src) as im:
                    ImageOps.exif_transpose(im).save(conv_png, format="PNG")
                normalized_paths.append(conv_png)

        res = _SHARED_DAEMON.run_batch(
            normalized_paths,
            lang_tag=lang_tag,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
            blocking_acquire=False,
        )
        if res is not None:
            return res

        # Paylaşılan sunucu meşgulse eşzamanlı ikinci bir geçici sunucu aç (bekleme/çakışma olmaz)
        temp_daemon = _WinRtOcrDaemon()
        try:
            out = temp_daemon.run_batch(
                normalized_paths,
                lang_tag=lang_tag,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
                blocking_acquire=True,
            )
            assert out is not None
            return out
        finally:
            temp_daemon.shutdown()


def _get_cached_ocr_font() -> pymupdf.Font:
    """Unicode destekli OCR font nesnesini diskten yalnızca bir kez yükleyip bellekte tutar."""
    global _CACHED_OCR_FONT
    if _CACHED_OCR_FONT is not None:
        return _CACHED_OCR_FONT
    with _OCR_FONT_LOCK:
        if _CACHED_OCR_FONT is None:
            fontfile = _pick_unicode_fontfile(bold=False, italic=False)
            _CACHED_OCR_FONT = pymupdf.Font(fontfile=fontfile) if fontfile else pymupdf.Font("helv")
        return _CACHED_OCR_FONT


def inject_ocr_text_layer(page: pymupdf.Page, ocr_data: dict) -> int:
    """
    OCR kelime koordinatlarını TextWriter ile TEK SEFERDE (~22x daha hızlı) sayfanın piksel
    görüntüsünü hiç değiştirmeden görünmez (render_mode=3) metin katmanı olarak gömer.
    """
    pw = float(ocr_data.get("width") or 0)
    ph = float(ocr_data.get("height") or 0)
    lines = ocr_data.get("lines") or ()
    if pw <= 0 or ph <= 0 or not lines:
        return 0

    rect = page.rect
    rw = max(1.0, float(rect.width))
    rh = max(1.0, float(rect.height))
    rx0 = float(rect.x0)
    ry0 = float(rect.y0)
    scale_x = rw / pw
    scale_y = rh / ph

    font_obj = _get_cached_ocr_font()
    tw_writer = pymupdf.TextWriter(rect)

    word_count = 0
    for ln in lines:
        for wd in ln.get("words") or ():
            txt = str(wd.get("text") or "").strip()
            if not txt:
                continue
            x_pt = rx0 + max(1.0, float(wd["x"]) * scale_x)
            y_pt = ry0 + max(1.0, float(wd["y"]) * scale_y)
            w_pt = max(2.0, float(wd["w"]) * scale_x)
            h_pt = max(4.0, float(wd["h"]) * scale_y)
            fs = max(4.5, min(72.0, h_pt * 0.90))
            tw_len = font_obj.text_length(txt, fontsize=fs)
            if tw_len > w_pt * 1.04:
                fs = max(3.5, fs * (w_pt / tw_len))
            base_y = min(ry0 + rh - 1.0, y_pt + h_pt * 0.84)
            tw_writer.append((x_pt, base_y), txt, font=font_obj, fontsize=fs)
            word_count += 1

    if word_count > 0:
        tw_writer.write_text(page, render_mode=3)
    return word_count


def apply_ocr_results_to_pdf_doc(
    doc: pymupdf.Document,
    page_results: list[tuple[int, dict]],
) -> tuple[int, int]:
    """Bellekte açık PDF belgesindeki hedef sayfalara OCR metin katmanını hızla işler."""
    updated_pages = 0
    total_words = 0
    for page_idx, ocr_data in page_results:
        if not (0 <= page_idx < doc.page_count):
            continue
        if not (ocr_data.get("lines") or ()):
            continue
        with mutate_page(doc, page_idx) as page:
            cnt = inject_ocr_text_layer(page, ocr_data)
        if cnt > 0:
            updated_pages += 1
            total_words += cnt
    return updated_pages, total_words


def _compute_optimal_ocr_dpi(page_rect: pymupdf.Rect, base_dpi: int = 150) -> int:
    """Sayfa boyutuna göre kaliteyi düşürmeden gereksiz megapiksel patlamasını önleyen akıllı DPI seçer."""
    w_pt = max(1.0, float(page_rect.width))
    h_pt = max(1.0, float(page_rect.height))
    long_pt = max(w_pt, h_pt)
    short_pt = min(w_pt, h_pt)

    dpi = max(96, int(base_dpi))
    # Küçük kırpılmış fiş/kart sayfalarında küçük puntolar net okunsun diye DPI yükselt
    if short_pt < 360.0 and dpi < 200:
        dpi = min(210, int(round(1200.0 * 72.0 / short_pt)))
    # Çok büyük poster/A0 sayfalarda WinRT 4096px sınırını ve RAM şişmesini aşmamak için tavan uygula
    max_px = (long_pt / 72.0) * dpi
    if max_px > 2450.0:
        dpi = max(96, int(2450.0 * 72.0 / long_pt))
    return dpi


def _render_pdf_pages_for_ocr(
    doc: pymupdf.Document,
    page_indices: list[int],
    tmp_dir: str,
    dpi: int = 150,
    progress_cb: Callable[[float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[str]:
    out_paths: list[str] = []
    total = max(1, len(page_indices))
    for i, p_idx in enumerate(page_indices):
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("OCR işlemi kullanıcı tarafından iptal edildi.")
        pg = doc[p_idx]
        eff_dpi = _compute_optimal_ocr_dpi(pg.rect, dpi)
        pix = pg.get_pixmap(dpi=eff_dpi, alpha=False, annots=False)
        out_p = os.path.join(tmp_dir, f"ocr_page_{p_idx:05d}.png")
        pix.save(out_p)
        del pix, pg
        out_paths.append(out_p)
        if progress_cb is not None and (i == 0 or (i + 1) % 3 == 0 or i + 1 == total):
            progress_cb(((i + 1) / total) * 0.22, f"Sayfa görüntüsü hazırlanıyor: {i + 1} / {total}...")
    return out_paths


def ocr_pdf_source_pages(
    pdf_path: str | None = None,
    pdf_bytes: bytes | None = None,
    page_indices: list[int] | None = None,
    only_missing_text: bool = False,
    lang_tag: str | None = None,
    dpi: int = 150,
    progress_cb: Callable[[float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[tuple[int, dict]]:
    """
    PDF kaynağını (doğrudan disk yolundan sıfır kopyayla veya bellek baytlarından) arka plan
    iş parçacığında açıp parça parça (chunked) OCR ile tarar; UI iş parçacığını hiç bloklamaz.
    """
    if not pdf_path and pdf_bytes is None:
        return []

    resolved_lang = lang_tag
    if not resolved_lang:
        langs = get_available_ocr_languages()
        resolved_lang = langs[0] if langs else "tr"

    doc_ctx = pymupdf.open(pdf_path) if pdf_path else pymupdf.open("pdf", pdf_bytes)
    with doc_ctx as doc:
        if page_indices is not None:
            valid_indices = [idx for idx in page_indices if 0 <= idx < doc.page_count]
        elif only_missing_text:
            missing: list[int] = []
            for p_i in range(doc.page_count):
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("OCR işlemi kullanıcı tarafından iptal edildi.")
                pg = doc[p_i]
                if not pg.get_text("text").strip():
                    missing.append(p_i)
                del pg
            valid_indices = missing if missing else list(range(doc.page_count))
        else:
            valid_indices = list(range(doc.page_count))

        if not valid_indices:
            return []

        # Büyük belgelerde disk geçici alanını şişirmemek için 16'şar sayfalık dilimler halinde işle
        all_results: list[tuple[int, dict]] = []
        total_pages = len(valid_indices)
        chunk_size = 16
        for start in range(0, total_pages, chunk_size):
            chunk_indices = valid_indices[start : start + chunk_size]
            with tempfile.TemporaryDirectory() as tmp:
                def _render_prog(fr: float, _msg: str, base=start):
                    if progress_cb is not None:
                        overall = (base + fr * len(chunk_indices)) / total_pages
                        progress_cb(overall, f"Sayfalar hazırlanıyor ({ min(total_pages, base + len(chunk_indices)) } / {total_pages})...")

                img_paths = _render_pdf_pages_for_ocr(
                    doc,
                    chunk_indices,
                    tmp,
                    dpi=dpi,
                    progress_cb=_render_prog,
                    cancel_event=cancel_event,
                )

                def _ocr_prog(fr: float, _msg: str, base=start, clen=len(chunk_indices)):
                    if progress_cb is not None:
                        done_global = min(total_pages, base + max(1, int(round(fr * clen))))
                        progress_cb(done_global / total_pages, f"OCR taranıyor: {done_global} / {total_pages} sayfa...")

                ocr_chunk = ocr_image_files(
                    img_paths,
                    lang_tag=resolved_lang,
                    progress_cb=_ocr_prog,
                    cancel_event=cancel_event,
                )
                all_results.extend(zip(chunk_indices, ocr_chunk))

        return all_results


def ocr_pdf_bytes_pages(
    pdf_bytes: bytes,
    page_indices: list[int],
    lang_tag: str = "tr",
    dpi: int = 150,
    progress_cb: Callable[[float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[tuple[int, dict]]:
    """Açık belgeden alınan bayt kopyasındaki seçili sayfaları iş parçacığı güvenli şekilde OCR ile tarar."""
    return ocr_pdf_source_pages(
        pdf_bytes=pdf_bytes,
        page_indices=page_indices,
        lang_tag=lang_tag,
        dpi=dpi,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )


def run_ocr_file_conversion(
    src_paths: list[str],
    target_path: str,
    output_kind: str = "searchable_pdf",
    lang_tag: str = "tr",
    dpi: int = 150,
    progress_cb: Callable[[float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> str:
    """
    Taranmış PDF veya görselleri (PNG/JPG/BMP/TIF) Windows OCR ile tarayıp
    Aranabilir PDF (.pdf) veya Düz Metin (.txt) dosyasına dönüştürür.
    """
    if not src_paths:
        raise ValueError("OCR uygulanacak dosya seçilmedi.")

    first_ext = os.path.splitext(src_paths[0])[1].lower()
    is_pdf = len(src_paths) == 1 and first_ext == ".pdf"

    if is_pdf:
        src_pdf = src_paths[0]
        page_results = ocr_pdf_source_pages(
            pdf_path=src_pdf,
            lang_tag=lang_tag,
            dpi=dpi,
            progress_cb=lambda fr, msg: progress_cb(fr * 0.88, msg) if progress_cb else None,
            cancel_event=cancel_event,
        )
        if output_kind == "txt":
            chunks: list[str] = []
            word_total = 0
            for p_idx, r in page_results:
                txt = (r.get("text") or "").strip()
                word_total += sum(len(ln.get("words") or ()) for ln in r.get("lines") or ())
                chunks.append(f"--- Sayfa {p_idx + 1} ---\n{txt}" if len(page_results) > 1 else txt)
            with open(target_path, "w", encoding="utf-8") as f:
                f.write("\n\n".join(chunks).strip() + "\n")
            return f"{len(page_results)} sayfa OCR ile metne aktarıldı (~{word_total} kelime)."

        with pymupdf.open(src_pdf) as doc:
            upd_pg, w_cnt = apply_ocr_results_to_pdf_doc(doc, page_results)
            if progress_cb is not None:
                progress_cb(0.95, "Aranabilir PDF kaydediliyor...")
            doc.save(target_path, garbage=3, deflate=True)
        return f"Aranabilir PDF oluşturuldu: {upd_pg}/{len(page_results)} sayfaya {w_cnt} kelime işlendi."

    # Görsel(ler) -> Düz Metin veya Aranabilir PDF
    ocr_res = ocr_image_files(src_paths, lang_tag=lang_tag, progress_cb=progress_cb, cancel_event=cancel_event)
    if output_kind == "txt":
        chunks = []
        w_cnt = 0
        for src_p, r in zip(src_paths, ocr_res):
            txt = (r.get("text") or "").strip()
            w_cnt += sum(len(ln.get("words") or ()) for ln in r.get("lines") or ())
            if len(src_paths) > 1:
                chunks.append(f"=== {os.path.basename(src_p)} ===\n{txt}")
            else:
                chunks.append(txt)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write("\n\n".join(chunks).strip() + "\n")
        return f"{len(src_paths)} görselden metin çıkarıldı (~{w_cnt} kelime)."

    with pymupdf.open() as pdf_doc:
        total_words = 0
        for i, (src_p, r) in enumerate(zip(src_paths, ocr_res)):
            with pymupdf.open(src_p) as img_doc:
                pdf_bytes = img_doc.convert_to_pdf()
            with pymupdf.open("pdf", pdf_bytes) as single_pdf:
                pdf_doc.insert_pdf(single_pdf)
            with mutate_page(pdf_doc, i) as pg:
                total_words += inject_ocr_text_layer(pg, r)
        if progress_cb is not None:
            progress_cb(0.95, "Aranabilir PDF kaydediliyor...")
        pdf_doc.save(target_path, garbage=3, deflate=True)
    return f"{len(src_paths)} görsel aranabilir PDF'e dönüştürüldü ({total_words} kelime)."
