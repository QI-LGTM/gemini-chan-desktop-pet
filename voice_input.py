"""
Pure Win32 (winmm.dll) Microphone Recorder, Permission Checker, VAD Continuous Voice Mode,
and Offline Windows Speech Recognition fallback for Gemini-chan Desktop Pet.
Zero C-extension dependencies -> 100% compatible with standalone PyInstaller .exe!
"""
import os
import io
import wave
import time
import math
import struct
import ctypes
from ctypes import wintypes
import threading
import subprocess

WAVE_MAPPER = 0xFFFFFFFF
WAVE_FORMAT_PCM = 1
CALLBACK_NULL = 0x00000000
WHDR_DONE = 0x00000001


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_char_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.POINTER(wintypes.ULONG)),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.POINTER(wintypes.ULONG)),
    ]


def open_mic_privacy_settings():
    """Jump straight to Windows 10/11 Microphone Privacy Settings page."""
    if os.name == "nt":
        try:
            os.startfile("ms-settings:privacy-microphone")
            return True
        except Exception:
            pass
    return False


def check_mic_permission():
    """
    Check Windows Registry Microphone Privacy Consent + hardware waveIn open test.
    Returns (ok: bool, message: str).
    """
    if os.name != "nt":
        return False, "当前仅支持 Windows 原生录音"

    # 1. Check Registry privacy switches
    try:
        import winreg
        for subkey in (
            r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone",
            r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged",
        ):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, "Value")
                    if str(val).lower() == "deny":
                        return False, "Windows 麦克风隐私权限已被关闭（桌面应用无录音权限），请点击开启权限。"
            except FileNotFoundError:
                pass
    except Exception:
        pass

    # 2. Check hardware device count
    winmm = ctypes.windll.winmm
    if winmm.waveInGetNumDevs() <= 0:
        return False, "未检测到可用的麦克风硬件，请检查耳机或麦克风连接。"

    # 3. Real 5ms probe open/close to trigger Windows desktop mic access check
    wfx = WAVEFORMATEX(WAVE_FORMAT_PCM, 1, 16000, 32000, 2, 16, 0)
    hwi = wintypes.HANDLE()
    res = winmm.waveInOpen(ctypes.byref(hwi), WAVE_MAPPER, ctypes.byref(wfx), 0, 0, CALLBACK_NULL)
    if res != 0:
        return False, f"无法打开麦克风（错误码 {res}），请检查系统麦克风权限或是否被独占。"
    winmm.waveInClose(hwi)
    return True, "麦克风权限与设备正常"


def _calc_rms(pcm_bytes):
    n = len(pcm_bytes) // 2
    if n <= 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", pcm_bytes[: n * 2])
    sq = sum(s * s for s in samples) / n
    return min(1.0, math.sqrt(sq) / 8500.0)


def _pcm_to_wav_bytes(pcm_bytes, sample_rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


class WinMMRecorder:
    """
    Lightweight pure-Win32 16kHz 16-bit mono recorder supporting:
    - Manual Click-to-Talk (start_manual / stop_manual)
    - Hands-Free Continuous VAD Call Mode (start_vad / stop_vad) with TTS echo pause!
    """

    SAMPLE_RATE = 16000
    CHUNK_SAMPLES = 1600  # 0.10s per buffer
    CHUNK_BYTES = CHUNK_SAMPLES * 2

    def __init__(self, on_level=None, on_utterance=None, is_tts_busy=None):
        self.on_level = on_level          # callback(float 0..1, str state_hint)
        self.on_utterance = on_utterance  # callback(bytes wav_data)
        self.is_tts_busy = is_tts_busy or (lambda: False)

        self._running = False
        self._mode = "manual"  # "manual" | "vad"
        self._thread = None
        self._manual_chunks = []
        self._lock = threading.Lock()

    @property
    def is_running(self):
        return self._running

    @property
    def mode(self):
        return self._mode

    def start_manual(self):
        self.stop(emit_manual=False)
        ok, msg = check_mic_permission()
        if not ok:
            return False, msg
        self._mode = "manual"
        self._manual_chunks = []
        self._running = True
        self._thread = threading.Thread(target=self._record_loop, daemon=True)
        self._thread.start()
        return True, "正在录音"

    def stop_manual_and_get_wav(self):
        if not self._running or self._mode != "manual":
            return b""
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.2)
        with self._lock:
            pcm = b"".join(self._manual_chunks)
            self._manual_chunks = []
        if len(pcm) < self.SAMPLE_RATE * 2 * 0.35:  # < 0.35s too short
            return b""
        return _pcm_to_wav_bytes(pcm, self.SAMPLE_RATE)

    def start_vad(self):
        self.stop(emit_manual=False)
        ok, msg = check_mic_permission()
        if not ok:
            return False, msg
        self._mode = "vad"
        self._running = True
        self._thread = threading.Thread(target=self._record_loop, daemon=True)
        self._thread.start()
        return True, "连续语音连麦已开启"

    def stop(self, emit_manual=False):
        was_manual = (self._running and self._mode == "manual")
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.2)
        self._thread = None
        if emit_manual and was_manual:
            with self._lock:
                pcm = b"".join(self._manual_chunks)
                self._manual_chunks = []
            if len(pcm) >= self.SAMPLE_RATE * 2 * 0.35 and self.on_utterance:
                self.on_utterance(_pcm_to_wav_bytes(pcm, self.SAMPLE_RATE))

    def _record_loop(self):
        winmm = ctypes.windll.winmm
        wfx = WAVEFORMATEX(WAVE_FORMAT_PCM, 1, self.SAMPLE_RATE, self.SAMPLE_RATE * 2, 2, 16, 0)
        hwi = wintypes.HANDLE()
        if winmm.waveInOpen(ctypes.byref(hwi), WAVE_MAPPER, ctypes.byref(wfx), 0, 0, CALLBACK_NULL) != 0:
            self._running = False
            return

        num_bufs = 6
        raw_bufs = [ctypes.create_string_buffer(self.CHUNK_BYTES) for _ in range(num_bufs)]
        hdrs = [WAVEHDR() for _ in range(num_bufs)]
        for i in range(num_bufs):
            hdrs[i].lpData = ctypes.cast(raw_bufs[i], ctypes.c_char_p)
            hdrs[i].dwBufferLength = self.CHUNK_BYTES
            hdrs[i].dwFlags = 0
            winmm.waveInPrepareHeader(hwi, ctypes.byref(hdrs[i]), ctypes.sizeof(WAVEHDR))
            winmm.waveInAddBuffer(hwi, ctypes.byref(hdrs[i]), ctypes.sizeof(WAVEHDR))

        winmm.waveInStart(hwi)

        # VAD state
        preroll = []
        speech_chunks = []
        speaking = False
        silence_ticks = 0
        noise_floor = 0.025
        tts_cooldown = 0
        manual_ticks = 0

        try:
            idx = 0
            while self._running:
                hdr = hdrs[idx]
                if not (hdr.dwFlags & WHDR_DONE):
                    time.sleep(0.02)
                    continue

                rec_len = hdr.dwBytesRecorded
                chunk = raw_bufs[idx].raw[:rec_len] if rec_len > 0 else b""

                # Re-queue buffer immediately
                hdr.dwFlags &= ~WHDR_DONE
                hdr.dwBytesRecorded = 0
                winmm.waveInAddBuffer(hwi, ctypes.byref(hdr), ctypes.sizeof(WAVEHDR))
                idx = (idx + 1) % num_bufs

                if not chunk:
                    continue

                lvl = _calc_rms(chunk)

                if self._mode == "manual":
                    with self._lock:
                        self._manual_chunks.append(chunk)
                    manual_ticks += 1
                    if self.on_level:
                        self.on_level(lvl, f"正在聆听 ({manual_ticks // 10}s)… 再点发送")
                    if manual_ticks >= 250:  # auto-cap 25s
                        self._running = False
                        with self._lock:
                            pcm = b"".join(self._manual_chunks)
                            self._manual_chunks = []
                        if len(pcm) >= self.SAMPLE_RATE * 2 * 0.4 and self.on_utterance:
                            self.on_utterance(_pcm_to_wav_bytes(pcm, self.SAMPLE_RATE))
                        break

                else:
                    # Continuous Hands-Free VAD mode: pause while Gemini-chan is speaking!
                    if self.is_tts_busy():
                        tts_cooldown = 5  # wait 0.5s after TTS ends to avoid room echo
                        speaking = False
                        speech_chunks.clear()
                        preroll.clear()
                        if self.on_level:
                            self.on_level(0.0, "Gemini 娘说话中…")
                        continue
                    if tts_cooldown > 0:
                        tts_cooldown -= 1
                        if self.on_level:
                            self.on_level(0.0, "等待回声消退…")
                        continue

                    thresh = max(0.045, min(0.14, noise_floor * 2.4 + 0.022))
                    if not speaking:
                        noise_floor = noise_floor * 0.94 + lvl * 0.06
                        preroll.append(chunk)
                        if len(preroll) > 4:  # keep 0.4s pre-roll
                            preroll.pop(0)
                        if lvl >= thresh:
                            speaking = True
                            silence_ticks = 0
                            speech_chunks = list(preroll)
                            if self.on_level:
                                self.on_level(lvl, "检测到说话，正在听…")
                        else:
                            if self.on_level:
                                self.on_level(lvl, "连麦待命：直接开口说话即可")
                    else:
                        speech_chunks.append(chunk)
                        if self.on_level:
                            self.on_level(lvl, "正在听你说…")
                        if lvl < thresh * 0.78:
                            silence_ticks += 1
                        else:
                            silence_ticks = 0

                        # End utterance after 1.1s silence OR 18s max length
                        if silence_ticks >= 11 or len(speech_chunks) >= 180:
                            speaking = False
                            pcm = b"".join(speech_chunks)
                            speech_chunks.clear()
                            preroll.clear()
                            # Require at least ~0.5s total audio (preroll + speech)
                            if len(pcm) >= self.SAMPLE_RATE * 2 * 0.55 and self.on_utterance:
                                if self.on_level:
                                    self.on_level(0.0, "识别思考中…")
                                self.on_utterance(_pcm_to_wav_bytes(pcm, self.SAMPLE_RATE))
        finally:
            try:
                winmm.waveInReset(hwi)
                for i in range(num_bufs):
                    winmm.waveInUnprepareHeader(hwi, ctypes.byref(hdrs[i]), ctypes.sizeof(WAVEHDR))
                winmm.waveInClose(hwi)
            except Exception:
                pass


def offline_windows_stt(wav_path):
    """Fallback offline speech-to-text using built-in Windows System.Speech.Recognition."""
    if os.name != "nt" or not os.path.exists(wav_path):
        return ""
    ps = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Speech; "
        "$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine("
        "  (New-Object System.Globalization.CultureInfo('zh-CN'))); "
        "$rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
        f"$rec.SetInputToWaveFile('{wav_path}'); "
        "$r = $rec.Recognize(); "
        "if ($r) { Write-Output $r.Text }"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return res.stdout.strip()
    except Exception:
        return ""
