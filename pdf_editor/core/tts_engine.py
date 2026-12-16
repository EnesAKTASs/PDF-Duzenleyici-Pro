"""Gelişmiş Windows WinRT / SAPI & opsiyonel Neural AI sesli okuma motoru.

Özellikler:
- Paragraf ve tire birleştirmeli akıllı cümle bölme (ondalıklar ve kısaltmalar cümleyi bölmez)
- Türkçe / İngilizce otomatik dil algılama ve her dile uygun ses yönlendirme (WinRT + SAPI5 birleşik)
- SSML noktalama mikro-duraklamaları, metin/sembol normalizasyonu ve sessizlik kuyruğu kırpma
- Arka planda sonraki cümle önden sentezleme (lookahead prefetch) ile cümleler arası kesintisiz geçiş
- İsteğe bağlı Gemini Neural TTS (API anahtarı tanımlıysa) ve çevrimdışı Windows sesine otomatik yedekleme
"""

from __future__ import annotations

import array
import atexit
import base64
import ctypes
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from html import escape as _xml_escape
from typing import Callable

from pdf_editor.core.text_selection import _has_word_gap

_ABBREV_WORDS = {
    "dr", "prof", "doç", "doc", "yrd", "arş", "ars", "gör", "gor", "uzm", "av", "müh", "muh",
    "vb", "vs", "vd", "bkz", "örn", "orn", "sf", "s", "c", "no", "say", "böl", "md",
    "km", "cm", "mm", "gr", "kg", "lt", "dk", "sn", "st", "yy",
    "mr", "mrs", "ms", "jr", "sr", "st", "fig", "eq", "tab", "sec", "ch", "vol", "rev",
    "inc", "ltd", "co", "corp", "etc", "al", "approx", "ca", "dept", "univ",
}

_TR_WORDS = {
    "ve", "veya", "ile", "bir", "bu", "şu", "o", "için", "icin", "olan", "olarak", "gibi",
    "daha", "çok", "cok", "kadar", "ama", "fakat", "ancak", "lakin", "değil", "degil",
    "üzerinde", "uzerinde", "arasında", "arasinda", "hakkında", "hakkinda", "tarafından",
    "sayfa", "bölüm", "bolum", "tablo", "şekil", "sekil", "sonra", "önce", "once",
    "nedeniyle", "göre", "gore", "her", "tüm", "tum", "bazı", "bazi", "ise", "da", "de",
    "mi", "mı", "mu", "mü", "ki", "var", "yok", "olanlar", "yeni", "genel", "birinci",
    "ikinci", "cumle", "cümle", "burada", "devam", "merhaba",
}

_EN_WORDS = {
    "the", "and", "or", "is", "are", "was", "were", "be", "been", "being", "to", "of",
    "in", "on", "at", "by", "for", "with", "from", "that", "this", "these", "those",
    "which", "who", "what", "when", "where", "how", "why", "not", "but", "however",
    "therefore", "between", "within", "through", "during", "using", "based", "into",
    "have", "has", "had", "can", "could", "will", "would", "should", "may", "might",
    "section", "figure", "table", "page", "system", "method", "results", "data",
    "an", "it", "its", "as", "if", "than", "then", "also", "such", "other", "more",
}

_GEMINI_TTS_VOICES = [
    ("gemini::Kore", "✨ Doğal AI Ses — Kore (TR / EN)", "tr/en"),
    ("gemini::Aoede", "✨ Doğal AI Ses — Aoede (TR / EN)", "tr/en"),
    ("gemini::Puck", "✨ Doğal AI Ses — Puck (TR / EN)", "tr/en"),
    ("gemini::Charon", "✨ Doğal AI Ses — Charon (TR / EN)", "tr/en"),
    ("gemini::Zephyr", "✨ Doğal AI Ses — Zephyr (TR / EN)", "tr/en"),
]

_PS_TTS_DAEMON = r"""
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[Console]::InputEncoding = $utf8NoBom
[Console]::OutputEncoding = $utf8NoBom

$useWinRT = $true
$synth = $null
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
}

$sapi = $null
try {
    Add-Type -AssemblyName System.Speech
    $sapi = New-Object System.Speech.Synthesis.SpeechSynthesizer
} catch {
    $sapi = $null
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
            $seenNames = New-Object 'System.Collections.Generic.HashSet[string]'
            if ($useWinRT) {
                foreach ($v in [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices) {
                    $seenNames.Add($v.DisplayName.ToLower()) | Out-Null
                    $list += @{ id = $v.Id; name = $v.DisplayName; lang = $v.Language; engine = "winrt" }
                }
            }
            if ($null -ne $sapi) {
                foreach ($iv in $sapi.GetInstalledVoices()) {
                    if (-not $iv.Enabled) { continue }
                    $vi = $iv.VoiceInfo
                    $shortN = ($vi.Name -replace '\s+Desktop$', '').ToLower()
                    if (-not $useWinRT -or (-not $seenNames.Contains($vi.Name.ToLower()) -and -not $seenNames.Contains($shortN))) {
                        $list += @{ id = ("sapi::" + $vi.Name); name = $vi.Name; lang = $vi.Culture.Name; engine = "sapi" }
                    }
                }
            }
            [Console]::Out.WriteLine((ConvertTo-Json -InputObject @{ ok = $true; voices = $list } -Compress))
            [Console]::Out.Flush()
            continue
        }

        $outWav = [string]$req.wav
        $txt = [string]$req.text
        $ssml = [string]$req.ssml
        $vid = [string]$req.voice_id
        $rate = [double]$req.rate
        if ($rate -lt 0.5) { $rate = 0.5 }
        if ($rate -gt 2.5) { $rate = 2.5 }

        $useSapi = ($null -ne $sapi) -and (($vid -like "sapi::*") -or (-not $useWinRT))
        if ($useSapi) {
            $sapiName = $vid
            if ($sapiName -like "sapi::*") { $sapiName = $sapiName.Substring(6) }
            if ($sapiName) {
                try { $sapi.SelectVoice($sapiName) } catch {}
            }
            $sapi.Rate = [int][Math]::Max(-10, [Math]::Min(10, [Math]::Round(($rate - 1.0) * 5.0)))
            $sapi.SetOutputToWaveFile($outWav)
            try {
                if ($ssml) {
                    try {
                        $sapi.SpeakSsml($ssml)
                    } catch {
                        $sapi.Speak($txt)
                    }
                } else {
                    $sapi.Speak($txt)
                }
            } finally {
                $sapi.SetOutputToNull()
            }
        } else {
            if ($vid) {
                $match = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Id -eq $vid -or $_.DisplayName -eq $vid } | Select-Object -First 1
                if ($match) { $synth.Voice = $match }
            }
            try { $synth.Options.SpeakingRate = $rate } catch {}
            $stream = $null
            if ($ssml) {
                try {
                    $op = $synth.SynthesizeSsmlToStreamAsync($ssml)
                    $t1 = $mSynth.Invoke($null, @($op))
                    $t1.Wait(-1) | Out-Null
                    $stream = $t1.Result
                } catch {
                    $stream = $null
                }
            }
            if ($null -eq $stream) {
                $op = $synth.SynthesizeTextToStreamAsync($txt)
                $t1 = $mSynth.Invoke($null, @($op))
                $t1.Wait(-1) | Out-Null
                $stream = $t1.Result
            }
            $sz = [uint32]$stream.Size
            $inp = $stream.GetInputStreamAt(0)
            $dr = New-Object Windows.Storage.Streams.DataReader($inp)
            $t2 = $mLoad.Invoke($null, @($dr.LoadAsync($sz)))
            $t2.Wait(-1) | Out-Null
            $bytes = New-Object byte[] $sz
            $dr.ReadBytes($bytes)
            [System.IO.File]::WriteAllBytes($outWav, $bytes)
            $dr.Dispose(); $inp.Dispose(); $stream.Dispose()
        }
        [Console]::Out.WriteLine((ConvertTo-Json -InputObject @{ ok = $true; wav = $outWav } -Compress))
        [Console]::Out.Flush()
    } catch {
        [Console]::Out.WriteLine((ConvertTo-Json -InputObject @{ ok = $false; error = $_.Exception.Message } -Compress))
        [Console]::Out.Flush()
    }
}
"""


def _read_gemini_api_key() -> str:
    env_k = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if env_k:
        return env_k
    try:
        from pdf_editor.services.translator import TranslationConfigManager
        cfg = TranslationConfigManager()
        prov = cfg.get_provider_config("gemini")
        return str(prov.get("api_key") or "").strip()
    except Exception:
        return ""


def detect_sentence_lang(text: str) -> str:
    """Metnin Türkçe ('tr') mi yoksa İngilizce ('en') mi olduğunu hızlı ve güvenilir biçimde belirler."""
    s = (text or "").strip()
    if not s:
        return "tr"
    tr_special = sum(1 for ch in s if ch in "çğıöşüÇĞİÖŞÜ")
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ]+", s.lower())
    if not words:
        return "tr"
    tr_hits = sum(1 for w in words if w in _TR_WORDS) + tr_special * 2
    en_hits = sum(1 for w in words if w in _EN_WORDS)
    if tr_special > 0 and tr_hits >= en_hits:
        return "tr"
    if en_hits > tr_hits and en_hits >= 1:
        return "en"
    if tr_hits > en_hits:
        return "tr"
    # Türkçe harf veya EN işlev kelimesi yoksa çoğunlukla kısa İngilizce terim veya ASCII Türkçe olabilir;
    # Türkçe özel ek kalıpları varsa 'tr' seç.
    if re.search(r"(?:lar|ler|yor|makt|sini|nız|niz|miz|muş|miş|dı|di|tı|ti)\b", " ".join(words)):
        return "tr"
    return "en" if (tr_special == 0 and any(len(w) >= 3 for w in words) and en_hits > 0) else "tr"


def normalize_speech_text(text: str, lang: str = "tr") -> str:
    """PDF kaynaklı gürültüleri temizleyip sesli okuma için doğal akışlı metne dönüştürür."""
    s = re.sub(r"\s+", " ", (text or "").strip())
    if not s:
        return ""
    link_word = "bağlantı" if lang == "tr" else "link"
    s = re.sub(r"https?://\S+|www\.\S+", link_word, s, flags=re.IGNORECASE)
    if lang == "tr":
        s = s.replace("°C", " santigrat derece ").replace("°F", " fahrenhayt ")
        s = re.sub(r"(?<!\w)%(\d+(?:[.,]\d+)?)", r"yüzde \1", s)
        s = re.sub(r"(\d+(?:[.,]\d+)?)\s*%", r"yüzde \1", s)
        s = s.replace("±", " artı eksi ").replace("≈", " yaklaşık ")
        s = s.replace("&", " ve ").replace("→", ", ").replace("⇒", ", ")
    else:
        s = s.replace("°C", " degrees Celsius ").replace("°F", " degrees Fahrenheit ")
        s = re.sub(r"(\d+(?:[.,]\d+)?)\s*%", r"\1 percent", s)
        s = s.replace("±", " plus or minus ").replace("≈", " approximately ")
        s = s.replace("&", " and ").replace("→", ", ").replace("⇒", ", ")
    # [12] gibi köşeli atıf numaralarını okunuşu bozmaması için sadeleştir
    s = re.sub(r"\s*\[(?:\d{1,3}(?:\s*[-,–]\s*\d{1,3})*)\]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def build_speech_ssml(norm_text: str, lang: str = "tr", *, voice_name: str = "") -> str:
    """Doğal tonlama ve nefes durakları içeren geçerli W3C SSML 1.0 belgesi üretir."""
    xml_lang = "tr-TR" if lang == "tr" else "en-US"
    safe = _xml_escape(norm_text, {'"': "&quot;", "'": "&apos;"})
    # Noktalama işaretlerinde robotik kesinti yerine doğal mikro-duraklar ekle
    safe = re.sub(r",\s+", ", <break time='115ms'/>", safe)
    safe = re.sub(r";\s+", "; <break time='175ms'/>", safe)
    safe = re.sub(r":\s+", ": <break time='175ms'/>", safe)
    safe = re.sub(r"\s+[—–-]\s+", " <break time='155ms'/>", safe)
    inner = safe
    if voice_name:
        v_safe = _xml_escape(voice_name, {'"': "&quot;", "'": "&apos;"})
        inner = f"<voice name='{v_safe}'>{safe}</voice>"
    return (
        f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='{xml_lang}'>"
        f"{inner}</speak>"
    )


def _parse_pcm_wav(wav_bytes: bytes) -> tuple[int, int, int, bytes] | None:
    """Harici wave modülü olmadan RIFF/WAVE PCM başlığını ve örnek verisini çözer."""
    if len(wav_bytes) < 44 or wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        return None
    nch = 0
    sr = 0
    bps = 0
    data_bytes = b""
    pos = 12
    total_len = len(wav_bytes)
    while pos + 8 <= total_len:
        cid = wav_bytes[pos : pos + 4]
        csz = struct.unpack_from("<I", wav_bytes, pos + 4)[0]
        c_start = pos + 8
        c_end = min(total_len, c_start + csz)
        if cid == b"fmt " and c_end - c_start >= 16:
            _fmt, nch, sr, _br, _ba, bps = struct.unpack_from("<HHIIHH", wav_bytes, c_start)
        elif cid == b"data":
            data_bytes = wav_bytes[c_start:c_end]
        pos = c_start + csz + (csz & 1)
    if nch <= 0 or sr <= 0 or bps != 16 or not data_bytes:
        return None
    return nch, sr, bps // 8, data_bytes


def _write_pcm_wav(pcm_bytes: bytes, out_path: str, sample_rate: int = 24000, channels: int = 1, sampwidth: int = 2) -> None:
    """Harici wave modülüne ihtiyaç duymadan standart RIFF/PCM .wav dosyası yazar."""
    byte_rate = sample_rate * channels * sampwidth
    block_align = channels * sampwidth
    bits_per_sample = sampwidth * 8
    data_sz = len(pcm_bytes)
    hdr = (
        b"RIFF"
        + struct.pack("<I", 36 + data_sz)
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, byte_rate, block_align, bits_per_sample)
        + b"data"
        + struct.pack("<I", data_sz)
    )
    with open(out_path, "wb") as wf:
        wf.write(hdr)
        wf.write(pcm_bytes)


def _trim_wav_silence(wav_path: str, *, threshold: int = 135, lead_ms: int = 25, tail_ms: int = 85) -> None:
    """Windows ses sentezleyicisinin WAV başı ve sonuna eklediği gereksiz ~400ms sessizliği kırpar."""
    try:
        with open(wav_path, "rb") as wf:
            parsed = _parse_pcm_wav(wf.read())
        if parsed is None:
            return
        nch, rate, sw, raw = parsed
        nframes = len(raw) // (nch * sw)
        if nframes <= 0:
            return
        samples = array.array("h")
        samples.frombytes(raw[: nframes * nch * sw])
        if sys.byteorder == "big":
            samples.byteswap()
        total = len(samples)
        first_idx = -1
        for i in range(0, total, nch):
            if any(abs(samples[i + c]) > threshold for c in range(nch)):
                first_idx = i // nch
                break
        if first_idx < 0:
            return
        last_idx = first_idx
        for i in range(total - nch, -1, -nch):
            if any(abs(samples[i + c]) > threshold for c in range(nch)):
                last_idx = i // nch
                break
        pad_head = int(rate * (lead_ms / 1000.0))
        pad_tail = int(rate * (tail_ms / 1000.0))
        s_frame = max(0, first_idx - pad_head)
        e_frame = min(nframes, last_idx + 1 + pad_tail)
        if e_frame - s_frame >= nframes - int(rate * 0.04):
            return
        if e_frame <= s_frame:
            return
        sliced = samples[s_frame * nch : e_frame * nch]
        if sys.byteorder == "big":
            sliced.byteswap()
        tmp_p = wav_path + ".trim"
        _write_pcm_wav(sliced.tobytes(), tmp_p, sample_rate=rate, channels=nch, sampwidth=sw)
        os.replace(tmp_p, wav_path)
    except Exception:
        try:
            if os.path.exists(wav_path + ".trim"):
                os.remove(wav_path + ".trim")
        except Exception:
            pass


class _WinMMPlayer:
    """Win32 winmm.dll mciSendStringW ile oynat/duraklat/sürdür/durdur WAV/MP3 denetleyicisi."""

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

    def open_and_play(self, media_path: str) -> bool:
        with self._lock:
            self._close_unlocked()
            mtype = "mpegvideo" if media_path.lower().endswith(".mp3") else "waveaudio"
            err, _ = self._mci(f'open "{media_path}" type {mtype} alias {self.alias}')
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


def _is_abbreviation_period(text: str, dot_idx: int) -> bool:
    """Noktanın ondalık sayı, sıra sayısı veya kısaltma parçası olup olmadığını denetler."""
    if dot_idx > 0 and dot_idx + 1 < len(text) and text[dot_idx - 1].isdigit() and text[dot_idx + 1].isdigit():
        return True
    if dot_idx + 1 < len(text) and text[dot_idx + 1] == ".":
        return True
    # '1. Giriş' gibi madde başı sıra numarası noktası cümle sonu değildir
    j = dot_idx - 1
    while j >= 0 and text[j].isalpha():
        j -= 1
    word = text[j + 1 : dot_idx].lower()
    if word in _ABBREV_WORDS:
        return True
    if len(word) == 1 and word.isalpha():
        # Örn: "e.g." veya "J. K. Rowling"
        return True
    # Sadece rakamlardan oluşan kısa madde numarası: örn. "1. Bölüm"
    k = dot_idx - 1
    digits = []
    while k >= 0 and text[k].isdigit():
        digits.append(text[k])
        k -= 1
    if digits and (k < 0 or text[k].isspace()):
        after = text[dot_idx + 1 :].lstrip()
        if after and len(digits) <= 3:
            return True
    return False


def _iter_unwrapped_sentence_spans(full_txt: str, max_chunk_chars: int = 260):
    """Ondalık, kısaltma ve çok kısa parçaları koruyarak cümle aralıkları (lo, hi) üretir."""
    n = len(full_txt)
    if n == 0:
        return
    start = 0
    i = 0
    while i < n:
        ch = full_txt[i]
        is_break = False
        if ch == "\n":
            is_break = True
            end = i
            while i < n and full_txt[i] == "\n":
                i += 1
        elif ch in "!?…":
            while i + 1 < n and full_txt[i + 1] in "!?…\"”’)]":
                i += 1
            end = i + 1
            i += 1
            is_break = True
        elif ch == ".":
            if not _is_abbreviation_period(full_txt, i):
                # Noktadan sonra kapanış tırnağı varsa dahil et
                j = i + 1
                while j < n and full_txt[j] in "\"”’)]":
                    j += 1
                # Sonraki anlamlı karakter boşluk/satır sonu/metin sonu olmalı (örn. a.b.com değil)
                if j >= n or full_txt[j].isspace():
                    end = j
                    i = j
                    is_break = True
                else:
                    i += 1
            else:
                i += 1
        else:
            i += 1

        if is_break:
            seg_lo, seg_hi = start, end
            yield from _split_long_clause(full_txt, seg_lo, seg_hi, max_chunk_chars)
            start = i

    if start < n:
        yield from _split_long_clause(full_txt, start, n, max_chunk_chars)


def _split_long_clause(full_txt: str, lo: int, hi: int, max_chars: int):
    while lo < hi and full_txt[lo].isspace():
        lo += 1
    while hi > lo and full_txt[hi - 1].isspace():
        hi -= 1
    if hi <= lo:
        return
    if (hi - lo) <= max_chars:
        yield (lo, hi)
        return
    cur = lo
    while (hi - cur) > max_chars:
        # Virgül / noktalı virgül / iki noktadan bölerek uzun cümleyi nefesli parçalara ayır
        win_start = cur + max(60, int(max_chars * 0.5))
        win_end = min(hi, cur + max_chars)
        cut = -1
        for k in range(win_end - 1, win_start - 1, -1):
            if full_txt[k] in ";:," and (k + 1 >= hi or full_txt[k + 1].isspace()):
                cut = k + 1
                break
        if cut < 0:
            for k in range(win_end - 1, win_start - 1, -1):
                if full_txt[k].isspace():
                    cut = k
                    break
        if cut <= cur:
            cut = win_end
        c_lo, c_hi = cur, cut
        while c_lo < c_hi and full_txt[c_lo].isspace():
            c_lo += 1
        while c_hi > c_lo and full_txt[c_hi - 1].isspace():
            c_hi -= 1
        if c_hi > c_lo:
            yield (c_lo, c_hi)
        cur = cut
    while cur < hi and full_txt[cur].isspace():
        cur += 1
    while hi > cur and full_txt[hi - 1].isspace():
        hi -= 1
    if hi > cur:
        yield (cur, hi)


def split_page_sentences(chars: list, start_lo: int = 0) -> list[dict]:
    """
    Sayfadaki karakter listesinden (`chars`) PDF satır sarma boşluklarını (line-wrap) birleştirerek
    akıcı cümle sınırları çıkarır; kapsayıcı `(lo, hi)` indeksleriyle döndürür.
    """
    if not chars or start_lo >= len(chars):
        return []

    # 1) Görsel PDF satırlarını geometrileriyle çıkar (paragraf akışını birleştirmek için)
    lines: list[dict] = []
    cur_line_chars: list[tuple[int, str, float, float, float, float]] = []
    cur_lkey = None

    def _flush_line():
        if not cur_line_chars:
            return
        line_str_parts: list[str] = []
        line_cidx: list[int] = []
        prev_tuple = None
        for idx_c, ch_s, x0, y0, x1, y1, raw_t in cur_line_chars:
            if prev_tuple is not None and isinstance(raw_t, tuple) and isinstance(prev_tuple, tuple):
                if _has_word_gap(prev_tuple, raw_t, factor=0.22):
                    if not (line_str_parts and line_str_parts[-1] == " ") and ch_s != " ":
                        line_str_parts.append(" ")
                        line_cidx.append(idx_c)
            prev_tuple = raw_t
            line_str_parts.append(ch_s)
            line_cidx.append(idx_c)
        ltxt = "".join(line_str_parts).strip()
        if not ltxt:
            return
        y0_min = min(item[3] for item in cur_line_chars)
        y1_max = max(item[5] for item in cur_line_chars)
        x0_min = min(item[2] for item in cur_line_chars)
        lines.append({
            "parts": line_str_parts,
            "cidx": line_cidx,
            "text": ltxt,
            "y0": y0_min,
            "y1": y1_max,
            "h": max(6.0, y1_max - y0_min),
            "x0": x0_min,
        })

    for c_idx in range(max(0, int(start_lo)), len(chars)):
        cur_char = chars[c_idx]
        if isinstance(cur_char, dict):
            ch = str(cur_char.get("c", " "))
            lkey = cur_char.get("line", 0)
            x0, y0, x1, y1 = 0.0, 0.0, 6.0, 10.0
        else:
            x0, y0, x1, y1 = float(cur_char[0]), float(cur_char[1]), float(cur_char[2]), float(cur_char[3])
            ch = str(cur_char[4])
            lkey = cur_char[5]
        if cur_lkey is not None and lkey != cur_lkey:
            _flush_line()
            cur_line_chars = []
        cur_lkey = lkey
        cur_line_chars.append((c_idx, ch, x0, y0, x1, y1, cur_char))
    _flush_line()

    if not lines:
        return []

    # 2) Satır kırılımlarını akıllıca birleştir (yalnız gerçek paragraf/başlık/madde başlarında \n bırak)
    str_parts: list[str] = []
    str_to_char: list[int] = []

    for idx_l, ln in enumerate(lines):
        parts = list(ln["parts"])
        cidx = list(ln["cidx"])
        # Sondaki boşlukları kırp
        while parts and parts[-1] == " ":
            parts.pop()
            cidx.pop()
        if not parts:
            continue

        if idx_l > 0 and str_parts:
            prev_ln = lines[idx_l - 1]
            prev_t = prev_ln["text"].rstrip()
            cur_t = ln["text"].lstrip()
            dy = ln["y0"] - prev_ln["y0"]
            ref_h = max(prev_ln["h"], ln["h"], 6.0)
            is_bullet = bool(re.match(r"^(?:[-•*●▪◦]|\d{1,3}[.)])\s+", cur_t))
            ends_sentence = bool(re.search(r"[.!?…:][\"”’\)\]]*$", prev_t))
            large_gap = dy > ref_h * 1.75 or dy < -ref_h * 0.5
            looks_heading = (len(prev_t.split()) <= 5 and dy > ref_h * 1.28 and not prev_t.endswith(","))

            # Tireli satır sonu birleştirme: "bilgi-\nsayar" -> "bilgisayar"
            if (
                len(prev_t) >= 2
                and prev_t[-1] == "-"
                and prev_t[-2].isalpha()
                and cur_t
                and cur_t[0].islower()
                and not large_gap
            ):
                # Son eklenen '-' karakterini sil
                while str_parts and str_parts[-1] in (" ", "-"):
                    removed = str_parts.pop()
                    str_to_char.pop()
                    if removed == "-":
                        break
            elif ends_sentence or large_gap or is_bullet or looks_heading:
                str_parts.append("\n")
                str_to_char.append(cidx[0])
            else:
                # Akıcı paragraf devamı -> tek boşlukla birleştir
                str_parts.append(" ")
                str_to_char.append(cidx[0])

        str_parts.extend(parts)
        str_to_char.extend(cidx)

    full_txt = "".join(str_parts)
    if not full_txt:
        return []

    out: list[dict] = []
    for s_lo, s_hi in _iter_unwrapped_sentence_spans(full_txt, max_chunk_chars=260):
        clean = re.sub(r"\s+", " ", full_txt[s_lo:s_hi]).strip()
        if len(clean) < 2 and not any(c.isalnum() for c in clean):
            continue
        c_lo = str_to_char[s_lo]
        c_hi = str_to_char[s_hi - 1]
        if c_hi >= c_lo:
            out.append({"lo": c_lo, "hi": c_hi, "text": clean})
    return out


class WindowsTTSEngine:
    """Kalıcı Windows WinRT/SAPI + opsiyonel Gemini Neural AI sentezleyicisi ve önden sentezlemeli oynatıcı."""

    AUTO_VOICE_ID = "__auto__"

    def __init__(self):
        self._proc_lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._player = _WinMMPlayer()
        self._ctrl_lock = threading.Lock()
        self._session_gen = 0
        self._paused = False
        self._stopped = True
        self._rate = 1.0
        self._voice_id = self.AUTO_VOICE_ID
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

    def _list_local_windows_voices(self) -> list[dict]:
        if self._voices_cache is not None:
            return list(self._voices_cache)
        try:
            res = self._rpc({"cmd": "voices"})
            voices = list(res.get("voices") or [])
            voices.sort(
                key=lambda v: (
                    0 if str(v.get("lang", "")).lower().startswith("tr") else (1 if str(v.get("lang", "")).lower().startswith("en") else 2),
                    0 if "natural" in str(v.get("name", "")).lower() else 1,
                    str(v.get("name", "")),
                )
            )
            self._voices_cache = voices
            return list(voices)
        except Exception:
            return []

    def list_voices(self) -> list[dict]:
        """Kullanılabilir yerel Windows (TR + EN) ve API anahtarı varsa Doğal AI seslerini listeler."""
        local_voices = self._list_local_windows_voices()
        out: list[dict] = [
            {"id": self.AUTO_VOICE_ID, "name": "Otomatik (TR / EN Akıllı)", "lang": "tr/en", "engine": "auto"}
        ]
        if _read_gemini_api_key():
            for vid, lbl, lg in _GEMINI_TTS_VOICES:
                out.append({"id": vid, "name": lbl, "lang": lg, "engine": "gemini"})
        for v in local_voices:
            out.append(v)
        return out

    def _pick_best_local_voice_for_lang(self, lang: str) -> dict | None:
        voices = self._list_local_windows_voices()
        if not voices:
            return None
        pref = "tr" if lang == "tr" else "en"
        cand = [v for v in voices if str(v.get("lang", "")).lower().startswith(pref)]
        if cand:
            return cand[0]
        return voices[0]

    def _synthesize_gemini_tts_wav(self, text: str, wav_path: str, voice_name: str, lang: str, api_key: str) -> bool:
        """Resmî Gemini TTS REST API üzerinden 24kHz PCM doğal insan sesi üretir (isteğe bağlı)."""
        style_cue = (
            "Doğal, akıcı ve vurgulu bir diksiyonla, sadece verilen metni Türkçe oku:"
            if lang == "tr"
            else "Read the following text naturally, smoothly, and expressively with no extra commentary:"
        )
        body = {
            "contents": [{"parts": [{"text": f"{style_cue} {text}"}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name or "Kore"}}
                },
            },
        }
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent"
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=18) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        for cand in raw.get("candidates") or ():
            parts = (cand.get("content") or {}).get("parts") or ()
            for p in parts:
                inl = p.get("inlineData") or {}
                b64 = inl.get("data")
                if b64:
                    pcm = base64.b64decode(b64)
                    mime = str(inl.get("mimeType") or "").lower()
                    m_rate = re.search(r"rate=(\d+)", mime)
                    sr = int(m_rate.group(1)) if m_rate else 24000
                    _write_pcm_wav(pcm, wav_path, sample_rate=sr, channels=1, sampwidth=2)
                    _trim_wav_silence(wav_path, lead_ms=20, tail_ms=70)
                    return True
        return False

    def synthesize_to_wav(self, text: str, wav_path: str, *, voice_id: str = "", rate: float = 1.0) -> str:
        raw_txt = (text or "").strip()
        if not raw_txt:
            raise ValueError("Okunacak metin boş.")
        lang = detect_sentence_lang(raw_txt)
        norm_txt = normalize_speech_text(raw_txt, lang=lang) or raw_txt
        chosen = voice_id or self._voice_id or self.AUTO_VOICE_ID

        # İsteğe bağlı Gemini Doğal AI Sesi seçildiyse önce dene, hata olursa Windows sesine kesintisiz dön
        if chosen.startswith("gemini::"):
            api_k = _read_gemini_api_key()
            if api_k:
                g_voice = chosen.split("::", 1)[1].strip() or "Kore"
                try:
                    if self._synthesize_gemini_tts_wav(norm_txt, wav_path, g_voice, lang, api_k):
                        return wav_path
                except Exception:
                    chosen = self.AUTO_VOICE_ID
            else:
                chosen = self.AUTO_VOICE_ID

        eff_voice_id = chosen
        eff_voice_obj: dict | None = None
        if eff_voice_id in ("", self.AUTO_VOICE_ID):
            eff_voice_obj = self._pick_best_local_voice_for_lang(lang)
            eff_voice_id = eff_voice_obj["id"] if eff_voice_obj else ""
        else:
            for v in self._list_local_windows_voices():
                if v["id"] == eff_voice_id:
                    eff_voice_obj = v
                    break

        is_sapi = eff_voice_id.startswith("sapi::")
        ssml = build_speech_ssml(
            norm_txt,
            lang=lang,
            voice_name="" if is_sapi else (eff_voice_obj.get("name", "") if eff_voice_obj else ""),
        )
        self._rpc({
            "cmd": "speak",
            "text": norm_txt,
            "ssml": ssml,
            "wav": wav_path,
            "voice_id": eff_voice_id,
            "rate": float(rate),
        })
        _trim_wav_silence(wav_path)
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
        """Cümle kuyruğunu önden sentezleme (lookahead prefetch) ile kesintisiz biçimde sırayla okur."""
        self.stop()
        with self._ctrl_lock:
            self._session_gen += 1
            gen = self._session_gen
            self._items = list(items)
            self._cur_idx = 0
            self._stopped = False
            self._paused = False
            self._voice_id = voice_id or self.AUTO_VOICE_ID
            self._rate = max(0.5, min(2.0, float(rate)))
            self._next_idx_req = None
            self._jump_event.clear()

        def _synth_cached_slot(slot_idx: int, cur_voice: str, cur_rate: float) -> str:
            item = self._items[slot_idx]
            h = hashlib.md5(f"{cur_voice}|{cur_rate:.2f}|{item['text']}".encode("utf-8")).hexdigest()[:10]
            wav_p = os.path.join(self._tmp_dir, f"utt_{gen}_{slot_idx}_{h}.wav")
            if os.path.isfile(wav_p) and os.path.getsize(wav_p) > 64:
                return wav_p
            return self.synthesize_to_wav(item["text"], wav_p, voice_id=cur_voice, rate=cur_rate)

        def _worker():
            idx = 0
            prefetch_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdfpro-tts-pre")
            futures: dict[int, Future] = {}

            def _schedule_prefetch(target_idx: int):
                if (
                    0 <= target_idx < len(self._items)
                    and target_idx not in futures
                    and not self._stopped
                    and self._session_gen == gen
                ):
                    futures[target_idx] = prefetch_pool.submit(
                        _synth_cached_slot, target_idx, self._voice_id, self._rate
                    )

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

                    fut = futures.pop(idx, None)
                    if fut is not None:
                        wav_p = fut.result()
                    else:
                        wav_p = _synth_cached_slot(idx, self._voice_id, self._rate)

                    # Mevcut cümle çalmaya başlar başlamaz sonraki cümleyi arka planda hazırla
                    _schedule_prefetch(idx + 1)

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
                            time.sleep(0.05)
                            continue
                        if self._player.mode() == "stopped":
                            break
                        time.sleep(0.03)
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
            finally:
                try:
                    prefetch_pool.shutdown(wait=False, cancel_futures=True)
                except Exception:
                    pass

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
        self._voice_id = voice_id or self.AUTO_VOICE_ID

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
