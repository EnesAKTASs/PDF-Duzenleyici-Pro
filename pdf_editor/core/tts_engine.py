"""Doğal insan sesli okuma (Gemini Neural AI + Çevrimdışı Piper Nöral + Windows WinRT/SAPI) motoru.

Özellikler:
- Tek iş parçacıklı WinMM ses aktörü (Windows MCI thread-affinity error 263 tamamen giderildi)
- Varsayılan insan doğallığında sesler: Kadın / Erkek seçenekleri (Gemini AI + Piper Çevrimdışı Nöral) + Windows yedek
- Zorunlu veya sayfa-bağlamlı Akıllı Türkçe / İngilizce dil yönlendirme
- Paragraf/tire birleştirmeli cümle bölme, nefes duraklı SSML, sessizlik kırpma ve paralel önden sentezleme (lookahead)
"""

from __future__ import annotations

import array
import atexit
import base64
import ctypes
import hashlib
import json
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import Future, ThreadPoolExecutor
from html import escape as _xml_escape
from typing import Callable

from pdf_editor.core.text_selection import _has_word_gap

_ABBREV_WORDS = {
    "dr", "prof", "doç", "doc", "yrd", "arş", "ars", "gör", "gor", "uzm", "av", "müh", "muh",
    "vb", "vs", "vd", "bkz", "örn", "orn", "sf", "s", "c", "no", "say", "böl", "md",
    "km", "cm", "mm", "gr", "kg", "lt", "dk", "sn", "st", "yy",
    "mr", "mrs", "ms", "jr", "sr", "fig", "eq", "tab", "sec", "ch", "vol", "rev",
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

# Resmî Gemini Studio Doğal İnsan Sesleri (Türkçe & İngilizce çok dilli)
_GEMINI_VOICES = [
    {"id": "gemini::Aoede", "name": "✨ Doğal AI — Kadın (Aoede)", "lang": "tr/en", "gender": "female", "engine": "gemini"},
    {"id": "gemini::Kore", "name": "✨ Doğal AI — Kadın 2 (Kore)", "lang": "tr/en", "gender": "female", "engine": "gemini"},
    {"id": "gemini::Charon", "name": "✨ Doğal AI — Erkek (Charon)", "lang": "tr/en", "gender": "male", "engine": "gemini"},
    {"id": "gemini::Puck", "name": "✨ Doğal AI — Erkek 2 (Puck)", "lang": "tr/en", "gender": "male", "engine": "gemini"},
    {"id": "gemini::Fenrir", "name": "✨ Doğal AI — Erkek 3 (Fenrir)", "lang": "tr/en", "gender": "male", "engine": "gemini"},
]

# Açık kaynak (MIT) Piper Çevrimdışı Nöral Ses Paketi kataloğu
_PIPER_BIN_URL = "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip"
_PIPER_VOICE_SPECS = [
    {
        "id": "piper::tr_female",
        "key": "tr_female",
        "name": "🎙️ Nöral Çevrimdışı — Türkçe Kadın (İlkiz)",
        "lang": "tr",
        "gender": "female",
        "onnx_file": "ilkiz.onnx",
        "onnx_url": "https://huggingface.co/ilkeraktuna/piper-tts-tr-ilkiz-medium/resolve/main/ilkiz.onnx",
        "json_url": "https://huggingface.co/ilkeraktuna/piper-tts-tr-ilkiz-medium/resolve/main/ilkiz.onnx.json",
    },
    {
        "id": "piper::tr_male",
        "key": "tr_male",
        "name": "🎙️ Nöral Çevrimdışı — Türkçe Erkek (Fahrettin)",
        "lang": "tr",
        "gender": "male",
        "onnx_file": "tr_TR-fahrettin-medium.onnx",
        "onnx_url": "https://huggingface.co/csukuangfj/vits-piper-tr_TR-fahrettin-medium/resolve/main/tr_TR-fahrettin-medium.onnx",
        "json_url": "https://huggingface.co/csukuangfj/vits-piper-tr_TR-fahrettin-medium/resolve/main/tr_TR-fahrettin-medium.onnx.json",
    },
    {
        "id": "piper::en_female",
        "key": "en_female",
        "name": "🎙️ Nöral Çevrimdışı — İngilizce Kadın (Amy)",
        "lang": "en",
        "gender": "female",
        "onnx_file": "en_US-amy-medium.onnx",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium.onnx.json",
    },
    {
        "id": "piper::en_male",
        "key": "en_male",
        "name": "🎙️ Nöral Çevrimdışı — İngilizce Erkek (Ryan)",
        "lang": "en",
        "gender": "male",
        "onnx_file": "en_US-ryan-medium.onnx",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx.json",
    },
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
                    $g = ""
                    try { $g = [string]$v.Gender } catch { $g = "" }
                    $list += @{ id = $v.Id; name = $v.DisplayName; lang = $v.Language; gender = $g.ToLower(); engine = "winrt" }
                }
            }
            if ($null -ne $sapi) {
                foreach ($iv in $sapi.GetInstalledVoices()) {
                    if (-not $iv.Enabled) { continue }
                    $vi = $iv.VoiceInfo
                    $shortN = ($vi.Name -replace '\s+Desktop$', '').ToLower()
                    if (-not $useWinRT -or (-not $seenNames.Contains($vi.Name.ToLower()) -and -not $seenNames.Contains($shortN))) {
                        $list += @{ id = ("sapi::" + $vi.Name); name = $vi.Name; lang = $vi.Culture.Name; gender = ([string]$vi.Gender).ToLower(); engine = "sapi" }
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


def get_piper_root() -> str:
    local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(local_app, "PDFDuzenleyiciPro", "piper_tts")


def get_piper_exe_path() -> str:
    return os.path.join(get_piper_root(), "piper", "piper.exe")


def get_installed_piper_voices() -> list[dict]:
    exe_p = get_piper_exe_path()
    if not os.path.isfile(exe_p):
        return []
    models_dir = os.path.join(get_piper_root(), "models")
    found: list[dict] = []
    for sp in _PIPER_VOICE_SPECS:
        onnx_p = os.path.join(models_dir, sp["onnx_file"])
        json_p = onnx_p + ".json"
        if os.path.isfile(onnx_p) and os.path.getsize(onnx_p) > 500_000 and os.path.isfile(json_p):
            found.append({
                "id": sp["id"],
                "name": sp["name"],
                "lang": sp["lang"],
                "gender": sp["gender"],
                "engine": "piper",
                "model_path": onnx_p,
            })
    return found


def is_piper_pack_ready() -> bool:
    return os.path.isfile(get_piper_exe_path()) and len(get_installed_piper_voices()) >= 2


def download_and_install_piper_pack(
    progress_cb: Callable[[float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[dict]:
    """Açık kaynak (MIT) Piper çevrimdışı nöral ses motorunu ve TR+EN Kadın/Erkek modellerini kurar."""
    root = get_piper_root()
    piper_dir = os.path.join(root, "piper")
    models_dir = os.path.join(root, "models")
    os.makedirs(piper_dir, exist_ok=True)
    os.makedirs(models_dir, exist_ok=True)

    def _download_file(url: str, dest: str, label: str, p_base: float, p_span: float):
        if os.path.isfile(dest) and os.path.getsize(dest) > 1000:
            return
        tmp_d = dest + ".part"
        req = urllib.request.Request(url, headers={"User-Agent": "PDFDuzenleyiciPro-TTS/3.3"})
        with urllib.request.urlopen(req, timeout=45) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            got = 0
            with open(tmp_d, "wb") as out_f:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError("İndirme kullanıcı tarafından iptal edildi.")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out_f.write(chunk)
                    got += len(chunk)
                    if progress_cb is not None and total > 0:
                        frac = min(1.0, got / total)
                        mb_g = got / (1024 * 1024)
                        mb_t = total / (1024 * 1024)
                        progress_cb(p_base + frac * p_span, f"{label} ({mb_g:.1f}/{mb_t:.1f} MB)")
        os.replace(tmp_d, dest)

    # 1) Piper çalıştırılabilir motoru
    if not os.path.isfile(get_piper_exe_path()):
        zip_p = os.path.join(root, "piper_windows_amd64.zip")
        _download_file(_PIPER_BIN_URL, zip_p, "Nöral ses motoru indiriliyor", 0.02, 0.14)
        if progress_cb is not None:
            progress_cb(0.17, "Ses motoru çıkartılıyor...")
        with zipfile.ZipFile(zip_p, "r") as zf:
            zf.extractall(root)
        try:
            os.remove(zip_p)
        except Exception:
            pass

    # 2) Türkçe Kadın/Erkek + İngilizce Kadın/Erkek modelleri
    n_sp = len(_PIPER_VOICE_SPECS)
    for i, sp in enumerate(_PIPER_VOICE_SPECS):
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("İndirme iptal edildi.")
        base_f = 0.20 + (i / n_sp) * 0.78
        span_f = 0.78 / n_sp
        onnx_dst = os.path.join(models_dir, sp["onnx_file"])
        json_dst = onnx_dst + ".json"
        _download_file(sp["json_url"], json_dst, f"{sp['name']} ayarları", base_f, span_f * 0.08)
        _download_file(sp["onnx_url"], onnx_dst, sp["name"], base_f + span_f * 0.08, span_f * 0.90)

    if progress_cb is not None:
        progress_cb(1.0, "✓ Çevrimdışı TR + EN Kadın/Erkek nöral ses paketi hazır!")
    return get_installed_piper_voices()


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


def detect_sentence_lang(text: str, *, page_lang_hint: str = "") -> str:
    """Metnin Türkçe ('tr') mi yoksa İngilizce ('en') mi olduğunu bağlam destekli algılar."""
    s = (text or "").strip()
    if not s:
        return page_lang_hint if page_lang_hint in ("tr", "en") else "tr"
    tr_special = sum(1 for ch in s if ch in "çğıöşüÇĞİÖŞÜ")
    words = re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ]+", s.lower())
    if not words:
        return page_lang_hint if page_lang_hint in ("tr", "en") else "tr"

    tr_hits = sum(1 for w in words if w in _TR_WORDS) + tr_special * 2
    en_hits = sum(1 for w in words if w in _EN_WORDS)
    if re.search(r"(?:lar|ler|yor|makt|sini|nız|niz|miz|muş|miş|dı|di|tı|ti)\b", " ".join(words)):
        tr_hits += 2

    if tr_special > 0 and tr_hits >= en_hits:
        return "tr"
    # Sayfa geneli dili belliyse tekil yabancı terimler dili zıplatmasın
    if page_lang_hint == "tr":
        if en_hits >= 2 and en_hits >= tr_hits + 2 and tr_special == 0:
            return "en"
        return "tr"
    if page_lang_hint == "en":
        if tr_hits >= 2 and tr_hits >= en_hits + 2:
            return "tr"
        return "en"

    if en_hits > tr_hits and en_hits >= 1:
        return "en"
    if tr_hits > en_hits:
        return "tr"
    return "tr"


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
    s = re.sub(r"\s*\[(?:\d{1,3}(?:\s*[-,–]\s*\d{1,3})*)\]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def build_speech_ssml(norm_text: str, lang: str = "tr", *, voice_name: str = "") -> str:
    """Doğal tonlama ve nefes durakları içeren geçerli W3C SSML 1.0 belgesi üretir."""
    xml_lang = "tr-TR" if lang == "tr" else "en-US"
    safe = _xml_escape(norm_text, {'"': "&quot;", "'": "&apos;"})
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
    """Ses sentezleyicisinin WAV başı ve sonuna eklediği gereksiz sessizliği kırpar."""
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
        if e_frame - s_frame >= nframes - int(rate * 0.04) or e_frame <= s_frame:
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
    """
    Tüm WinMM mciSendStringW çağrılarını TEK kalıcı aktör iş parçacığı üzerinden çalıştıran oynatıcı.
    Windows MCI cihaz takma adları thread-affine olduğundan pause/resume/stop/close mutlaka aynı thread'den çağrılmalıdır.
    """

    def __init__(self, alias: str = "pdfpro_tts_ch"):
        self.alias = alias
        self._cmd_q: queue.SimpleQueue = queue.SimpleQueue()
        self._opened = False
        self._paused = False
        self._actor = threading.Thread(target=self._actor_loop, name="pdfpro-winmm-actor", daemon=True)
        self._actor.start()

    def _actor_loop(self):
        winmm = ctypes.windll.winmm if sys.platform == "win32" else None

        def mci(cmd: str) -> tuple[int, str]:
            if winmm is None:
                return 0, ""
            buf = ctypes.create_unicode_buffer(256)
            err = winmm.mciSendStringW(cmd, buf, 255, 0)
            return int(err), buf.value

        def close_dev():
            if self._opened:
                mci(f"stop {self.alias}")
                mci(f"close {self.alias}")
                self._opened = False
                self._paused = False

        while True:
            item = self._cmd_q.get()
            if item is None:
                close_dev()
                return
            op, arg, ev, res_box = item
            try:
                if op == "open_play":
                    close_dev()
                    mtype = "mpegvideo" if str(arg).lower().endswith(".mp3") else "waveaudio"
                    err, _ = mci(f'open "{arg}" type {mtype} alias {self.alias}')
                    if err != 0:
                        res_box["val"] = False
                    else:
                        self._opened = True
                        self._paused = False
                        err2, _ = mci(f"play {self.alias}")
                        res_box["val"] = (err2 == 0)
                elif op == "pause":
                    if self._opened and not self._paused:
                        err, _ = mci(f"pause {self.alias}")
                        self._paused = (err == 0) or self._paused
                    res_box["val"] = True
                elif op == "resume":
                    if self._opened and self._paused:
                        err, _ = mci(f"resume {self.alias}")
                        if err != 0:
                            mci(f"play {self.alias}")
                        self._paused = False
                    res_box["val"] = True
                elif op == "mode":
                    if not self._opened:
                        res_box["val"] = "stopped"
                    elif self._paused:
                        res_box["val"] = "paused"
                    else:
                        err, val = mci(f"status {self.alias} mode")
                        res_box["val"] = (val or "stopped").strip().lower() if err == 0 else "stopped"
                elif op == "stop":
                    close_dev()
                    res_box["val"] = True
            except Exception:
                res_box["val"] = False if op == "open_play" else ("stopped" if op == "mode" else True)
            finally:
                if ev is not None:
                    ev.set()

    def _call(self, op: str, arg=None, *, wait: bool = True, timeout: float = 4.0):
        ev = threading.Event() if wait else None
        res_box: dict = {}
        self._cmd_q.put((op, arg, ev, res_box))
        if ev is not None:
            ev.wait(timeout=timeout)
            return res_box.get("val")
        return None

    def open_and_play(self, media_path: str) -> bool:
        return bool(self._call("open_play", media_path))

    def pause(self):
        self._call("pause")

    def resume(self):
        self._call("resume")

    def mode(self) -> str:
        val = self._call("mode")
        return str(val or "stopped")

    def stop_and_close(self):
        self._call("stop")

    def shutdown(self):
        self._call("stop")


def _is_abbreviation_period(text: str, dot_idx: int) -> bool:
    """Noktanın ondalık sayı, sıra sayısı veya kısaltma parçası olup olmadığını denetler."""
    if dot_idx > 0 and dot_idx + 1 < len(text) and text[dot_idx - 1].isdigit() and text[dot_idx + 1].isdigit():
        return True
    if dot_idx + 1 < len(text) and text[dot_idx + 1] == ".":
        return True
    j = dot_idx - 1
    while j >= 0 and text[j].isalpha():
        j -= 1
    word = text[j + 1 : dot_idx].lower()
    if word in _ABBREV_WORDS or (len(word) == 1 and word.isalpha()):
        return True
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


def _iter_unwrapped_sentence_spans(full_txt: str, max_chunk_chars: int = 280):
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
                j = i + 1
                while j < n and full_txt[j] in "\"”’)]":
                    j += 1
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
            yield from _split_long_clause(full_txt, start, end, max_chunk_chars)
            start = i

    if start < n:
        yield from _split_long_clause(full_txt, start, n, max_chunk_chars)


def split_page_sentences(chars: list, start_lo: int = 0) -> list[dict]:
    """
    Sayfadaki karakter listesinden (`chars`) PDF satır sarma boşluklarını (line-wrap) ve tireleri birleştirerek
    akıcı cümle sınırları çıkarır; kapsayıcı `(lo, hi)` indeksleriyle döndürür.
    """
    if not chars or start_lo >= len(chars):
        return []

    lines: list[dict] = []
    cur_line_chars: list[tuple] = []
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

    str_parts: list[str] = []
    str_to_char: list[int] = []

    for idx_l, ln in enumerate(lines):
        parts = list(ln["parts"])
        cidx = list(ln["cidx"])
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

            if (
                len(prev_t) >= 2
                and prev_t[-1] == "-"
                and prev_t[-2].isalpha()
                and cur_t
                and cur_t[0].islower()
                and not large_gap
            ):
                while str_parts and str_parts[-1] in (" ", "-"):
                    removed = str_parts.pop()
                    str_to_char.pop()
                    if removed == "-":
                        break
            elif ends_sentence or large_gap or is_bullet or looks_heading:
                str_parts.append("\n")
                str_to_char.append(cidx[0])
            else:
                str_parts.append(" ")
                str_to_char.append(cidx[0])

        str_parts.extend(parts)
        str_to_char.extend(cidx)

    full_txt = "".join(str_parts)
    if not full_txt:
        return []

    page_hint = detect_sentence_lang(full_txt)
    out: list[dict] = []
    for s_lo, s_hi in _iter_unwrapped_sentence_spans(full_txt, max_chunk_chars=280):
        clean = re.sub(r"\s+", " ", full_txt[s_lo:s_hi]).strip()
        if len(clean) < 2 and not any(c.isalnum() for c in clean):
            continue
        c_lo = str_to_char[s_lo]
        c_hi = str_to_char[s_hi - 1]
        if c_hi >= c_lo:
            out.append({
                "lo": c_lo,
                "hi": c_hi,
                "text": clean,
                "page_lang": page_hint,
            })
    return out


class WindowsTTSEngine:
    """Gemini Neural AI + Çevrimdışı Piper Nöral + Windows WinRT/SAPI çok katmanlı sesli okuma yöneticisi."""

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
        self._forced_lang = "auto"  # 'auto', 'tr', 'en'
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
                raise RuntimeError("Windows sesli okuma yalnızca Windows üzerinde kullanılabilir.")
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
                raise RuntimeError("Windows ses sentezleyici başlatılamadı.")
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
            for v in voices:
                lg = str(v.get("lang", "")).lower()
                g = str(v.get("gender", "")).lower()
                g_tr = "Kadın" if g == "female" else ("Erkek" if g == "male" else "")
                lg_tr = "Türkçe" if lg.startswith("tr") else ("İngilizce" if lg.startswith("en") else v.get("lang", ""))
                tag = f"{lg_tr} {g_tr}".strip()
                v["label"] = f"💻 {v['name']} ({tag})" if tag else f"💻 {v['name']}"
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
        """Kullanılabilir en doğal (Gemini AI + Piper Çevrimdışı Nöral + Windows) Kadın/Erkek seslerini listeler."""
        has_gem = bool(_read_gemini_api_key())
        piper_vs = get_installed_piper_voices()
        win_vs = self._list_local_windows_voices()

        out: list[dict] = []
        if has_gem or piper_vs:
            out.append({
                "id": self.AUTO_VOICE_ID,
                "name": "🌟 Otomatik (En Doğal İnsan Sesi)",
                "lang": "tr/en",
                "engine": "auto",
            })
        else:
            out.append({
                "id": self.AUTO_VOICE_ID,
                "name": "Otomatik (TR / EN Akıllı)",
                "lang": "tr/en",
                "engine": "auto",
            })

        if has_gem:
            out.extend(_GEMINI_VOICES)

        for pv in piper_vs:
            out.append(pv)

        out.append({
            "id": "win::auto",
            "name": "💻 Windows Yerleşik (TR Erkek / EN Kadın)",
            "lang": "tr/en",
            "engine": "win_auto",
        })
        for wv in win_vs:
            item = dict(wv)
            item["name"] = wv.get("label", wv["name"])
            out.append(item)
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

    def _synthesize_piper_wav(self, text: str, wav_path: str, model_path: str, rate: float) -> bool:
        exe_p = get_piper_exe_path()
        if not os.path.isfile(exe_p) or not os.path.isfile(model_path):
            return False
        length_scale = max(0.45, min(2.0, 1.0 / max(0.5, float(rate))))
        no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        res = subprocess.run(
            [exe_p, "--model", model_path, "--output_file", wav_path, "--length_scale", f"{length_scale:.2f}"],
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=25,
            creationflags=no_win,
        )
        if res.returncode == 0 and os.path.isfile(wav_path) and os.path.getsize(wav_path) > 500:
            _trim_wav_silence(wav_path, lead_ms=20, tail_ms=70)
            return True
        return False

    def _synthesize_gemini_tts_wav(self, text: str, wav_path: str, voice_name: str, lang: str, api_key: str, rate: float = 1.0) -> bool:
        if lang == "tr":
            speed_note = "sakin ve tane tane" if rate < 0.92 else ("biraz hızlı ve enerjik" if rate > 1.15 else "doğal, akıcı ve sıcak")
            style_cue = f"Bu Türkçe metni {speed_note} gerçek bir insan spiker tonlamasıyla oku:"
        else:
            speed_note = "calmly and slowly" if rate < 0.92 else ("briskly and clearly" if rate > 1.15 else "naturally, warmly, and fluidly")
            style_cue = f"Read this English text {speed_note} like a natural human narrator:"

        body = {
            "contents": [{"parts": [{"text": f"{style_cue} {text}"}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name or "Aoede"}}
                },
            },
        }
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent"
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=22) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        for cand in raw.get("candidates") or ():
            for p in (cand.get("content") or {}).get("parts") or ():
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

    def synthesize_to_wav(
        self,
        text: str,
        wav_path: str,
        *,
        voice_id: str = "",
        rate: float = 1.0,
        forced_lang: str = "",
        page_lang_hint: str = "",
    ) -> str:
        raw_txt = (text or "").strip()
        if not raw_txt:
            raise ValueError("Okunacak metin boş.")
        fl = (forced_lang or self._forced_lang or "auto").lower()
        lang = fl if fl in ("tr", "en") else detect_sentence_lang(raw_txt, page_lang_hint=page_lang_hint)
        norm_txt = normalize_speech_text(raw_txt, lang=lang) or raw_txt
        chosen = voice_id or self._voice_id or self.AUTO_VOICE_ID

        # 1) Açıkça Piper seçildiyse veya Otomatik modda yerel Piper kuruluysa
        piper_map = {pv["id"]: pv for pv in get_installed_piper_voices()}
        if chosen.startswith("piper::"):
            pv = piper_map.get(chosen)
            if pv and self._synthesize_piper_wav(norm_txt, wav_path, pv["model_path"], rate):
                return wav_path
            chosen = self.AUTO_VOICE_ID

        if chosen == self.AUTO_VOICE_ID and piper_map:
            pref_id = "piper::tr_female" if lang == "tr" else "piper::en_female"
            alt_id = "piper::tr_male" if lang == "tr" else "piper::en_male"
            pv = piper_map.get(pref_id) or piper_map.get(alt_id)
            if pv and self._synthesize_piper_wav(norm_txt, wav_path, pv["model_path"], rate):
                return wav_path

        # 2) Açıkça Gemini seçildiyse veya Otomatik modda Gemini anahtarı varsa (insan doğallığı önceliği!)
        api_k = _read_gemini_api_key()
        if chosen.startswith("gemini::") or (chosen == self.AUTO_VOICE_ID and api_k):
            g_voice = chosen.split("::", 1)[1].strip() if chosen.startswith("gemini::") else "Aoede"
            if api_k:
                try:
                    if self._synthesize_gemini_tts_wav(norm_txt, wav_path, g_voice, lang, api_k, rate=float(rate)):
                        return wav_path
                except Exception:
                    pass
            chosen = "win::auto"

        # 3) Windows WinRT / SAPI5 yerel yedek
        eff_voice_id = "" if chosen in ("", self.AUTO_VOICE_ID, "win::auto") else chosen
        eff_voice_obj: dict | None = None
        if not eff_voice_id:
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

    def _cleanup_old_temp_wavs(self, keep_prefix: str):
        try:
            for fn in os.listdir(self._tmp_dir):
                if fn.startswith("utt_") and not fn.startswith(keep_prefix):
                    try:
                        os.remove(os.path.join(self._tmp_dir, fn))
                    except Exception:
                        pass
        except Exception:
            pass

    def speak_queue(
        self,
        items: list[dict],
        *,
        voice_id: str = "",
        rate: float = 1.0,
        forced_lang: str = "auto",
        on_item: Callable[[int, int, dict], None] | None = None,
        on_done: Callable[[int], None] | None = None,
        on_error: Callable[[int, str], None] | None = None,
        session_gen_cb: Callable[[int], None] | None = None,
    ):
        """Cümle kuyruğunu paralel önden sentezleme (2 slot lookahead) ve aktör tabanlı WinMM ile oynatır."""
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
            self._forced_lang = forced_lang if forced_lang in ("auto", "tr", "en") else "auto"
            self._next_idx_req = None
            self._jump_event.clear()

        if session_gen_cb is not None:
            session_gen_cb(gen)

        self._cleanup_old_temp_wavs(f"utt_{gen}_")

        def _synth_slot(slot_idx: int, v_id: str, r_val: float, l_val: str) -> str:
            os.makedirs(self._tmp_dir, exist_ok=True)
            item = self._items[slot_idx]
            h = hashlib.md5(f"{v_id}|{r_val:.2f}|{l_val}|{item['text']}".encode("utf-8")).hexdigest()[:10]
            wav_p = os.path.join(self._tmp_dir, f"utt_{gen}_{slot_idx}_{h}.wav")
            if os.path.isfile(wav_p) and os.path.getsize(wav_p) > 64:
                return wav_p
            return self.synthesize_to_wav(
                item["text"],
                wav_p,
                voice_id=v_id,
                rate=r_val,
                forced_lang=l_val,
                page_lang_hint=str(item.get("page_lang") or ""),
            )

        def _worker():
            idx = 0
            prefetch_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pdfpro-tts-pre")
            futures: dict[tuple[int, str, float, str], Future] = {}

            def _ensure_prefetched(target_idx: int):
                v_cur, r_cur, l_cur = self._voice_id, self._rate, self._forced_lang
                key = (target_idx, v_cur, r_cur, l_cur)
                if (
                    0 <= target_idx < len(self._items)
                    and key not in futures
                    and not self._stopped
                    and self._session_gen == gen
                ):
                    futures[key] = prefetch_pool.submit(_synth_slot, target_idx, v_cur, r_cur, l_cur)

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
                        on_item(gen, idx, item)

                    # Sonraki 2 cümleyi paralel arka planda hazırla
                    _ensure_prefetched(idx + 1)
                    _ensure_prefetched(idx + 2)

                    cur_key = (idx, self._voice_id, self._rate, self._forced_lang)
                    fut = futures.pop(cur_key, None)
                    if fut is not None:
                        wav_p = fut.result()
                    else:
                        wav_p = _synth_slot(idx, self._voice_id, self._rate, self._forced_lang)

                    if self._stopped or self._session_gen != gen:
                        return
                    while self._paused and not self._stopped and self._session_gen == gen:
                        if self._jump_event.is_set():
                            break
                        time.sleep(0.04)
                    if self._stopped or self._session_gen != gen:
                        return
                    if self._jump_event.is_set():
                        self._jump_event.clear()
                        if self._next_idx_req is not None:
                            continue

                    if not self._player.open_and_play(wav_p):
                        raise RuntimeError("Windows ses cihazı başlatılamadı.")

                    while not self._stopped and self._session_gen == gen:
                        if self._jump_event.is_set():
                            self._jump_event.clear()
                            self._player.stop_and_close()
                            break
                        if self._paused:
                            time.sleep(0.04)
                            continue
                        if self._player.mode() == "stopped":
                            break
                        time.sleep(0.03)
                    else:
                        if self._session_gen == gen:
                            self._player.stop_and_close()
                        return

                    if self._next_idx_req is not None:
                        continue
                    idx += 1

                if not self._stopped and self._session_gen == gen:
                    self._stopped = True
                    self._player.stop_and_close()
                    if on_done is not None:
                        on_done(gen)
            except Exception as exc:
                if not self._stopped and self._session_gen == gen:
                    self._stopped = True
                    self._player.stop_and_close()
                    if on_error is not None:
                        on_error(gen, str(exc))
            finally:
                for f in futures.values():
                    f.cancel()
                try:
                    prefetch_pool.shutdown(wait=False, cancel_futures=True)
                except Exception:
                    pass

        self._play_thread = threading.Thread(target=_worker, name="pdfpro-tts", daemon=True)
        self._play_thread.start()

    def pause(self):
        if self._stopped:
            return
        self._paused = True
        self._player.pause()

    def resume(self):
        if self._stopped:
            return
        self._paused = False
        self._player.resume()

    def set_rate(self, rate: float):
        self._rate = max(0.5, min(2.0, float(rate)))
        if not self._stopped and self._items:
            self._next_idx_req = self._cur_idx
            self._paused = False
            self._jump_event.set()

    def set_voice(self, voice_id: str):
        self._voice_id = voice_id or self.AUTO_VOICE_ID
        if not self._stopped and self._items:
            self._next_idx_req = self._cur_idx
            self._paused = False
            self._jump_event.set()

    def set_forced_lang(self, lang_code: str):
        self._forced_lang = lang_code if lang_code in ("auto", "tr", "en") else "auto"
        if not self._stopped and self._items:
            self._next_idx_req = self._cur_idx
            self._paused = False
            self._jump_event.set()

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
            self._next_idx_req = None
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
        try:
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
        except Exception:
            pass


_GLOBAL_TTS: WindowsTTSEngine | None = None


def get_tts_engine() -> WindowsTTSEngine:
    global _GLOBAL_TTS
    if _GLOBAL_TTS is None:
        _GLOBAL_TTS = WindowsTTSEngine()
        atexit.register(_GLOBAL_TTS.shutdown)
    return _GLOBAL_TTS
