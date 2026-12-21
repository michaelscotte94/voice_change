"""Capture speech, rewrite it in a US voice, and play it to a chosen output."""

from __future__ import annotations

import os
import queue
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
MODELS_DIR.mkdir(exist_ok=True)
os.environ.setdefault("HF_HOME", str(MODELS_DIR / "hf"))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(MODELS_DIR / "hf"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = int(SAMPLE_RATE * FRAME_MS / 1000)
SILENCE_END_MS = 420
MIN_SPEECH_MS = 380
MAX_SPEECH_MS = 2400
TTS_RATE = 24000

StatusFn = Callable[[str], None]


def _retry_windows_lock(action, attempts: int = 8):
    """Retry model downloads when Windows Defender briefly locks a new file."""
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return action()
        except PermissionError as exc:
            last_error = exc
            time.sleep(1.2 * (attempt + 1))
        except OSError as exc:
            if getattr(exc, "winerror", None) != 32:
                raise
            last_error = exc
            time.sleep(1.2 * (attempt + 1))
    assert last_error is not None
    raise last_error


def pick_compute() -> tuple[str, str, str]:
    """Return (device, whisper_model, compute_type)."""
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda", "small.en", "float16"
    except Exception:
        pass
    return "cpu", "base.en", "int8"


def resample_audio(audio: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if src_rate == dst_rate or audio.size == 0:
        return audio
    duration = audio.size / float(src_rate)
    dst_len = max(1, int(round(duration * dst_rate)))
    src_x = np.linspace(0.0, 1.0, num=audio.size, endpoint=False)
    dst_x = np.linspace(0.0, 1.0, num=dst_len, endpoint=False)
    return np.interp(dst_x, src_x, audio).astype(np.float32)


def _to_mono(frames: np.ndarray) -> np.ndarray:
    data = np.asarray(frames, dtype=np.float32)
    if data.ndim == 1:
        return data
    return data.mean(axis=1)


class VoiceEngine:
    def __init__(self, on_status: StatusFn | None = None) -> None:
        self.on_status = on_status or (lambda _msg: None)
        self.device_name, self.whisper_name, self.compute_type = pick_compute()
        self.whisper = None
        self.tts = None
        self.voice_id = "af_heart"
        self._ready = False
        self._running = False
        self._mode = "idle"  # idle | call | test
        self._input_stream: sd.InputStream | None = None
        self._output_stream: sd.OutputStream | None = None
        self._monitor_stream: sd.OutputStream | None = None
        self._capture_q: queue.Queue[np.ndarray] = queue.Queue()
        self._phrase_q: queue.Queue[np.ndarray | None] = queue.Queue()
        self._play_chunks: deque[np.ndarray] = deque()
        self._monitor_chunks: deque[np.ndarray] = deque()
        self._play_lock = threading.Lock()
        self._monitor_lock = threading.Lock()
        self._play_offset = 0
        self._monitor_offset = 0
        self._current_play: np.ndarray | None = None
        self._current_monitor: np.ndarray | None = None
        self._mic_rate = SAMPLE_RATE
        self._monitor_rate = 48000
        self._worker: threading.Thread | None = None
        self._collector: threading.Thread | None = None
        self._output_rate = 48000
        self._test_done = threading.Event()
        self._heard_speech = False

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def running(self) -> bool:
        return self._running

    def load_models(self) -> None:
        self.on_status("Loading speech models. First launch can take a few minutes...")
        from faster_whisper import WhisperModel

        self.whisper = _retry_windows_lock(
            lambda: WhisperModel(
                self.whisper_name,
                device=self.device_name,
                compute_type=self.compute_type,
                download_root=str(MODELS_DIR / "whisper"),
            )
        )

        self.on_status("Loading the US voice...")
        self._prepare_espeak()
        from kokoro import KPipeline

        self.tts = _retry_windows_lock(lambda: KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M"))
        # Warm the voice so the first real sentence is fast.
        def _warm() -> None:
            for voice_id in ("af_heart", "af_bella", "af_sarah", "am_adam", "am_michael"):
                self.tts.load_voice(voice_id)
            for _gs, _ps, _audio in self.tts("Ready.", voice=self.voice_id):
                break

        _retry_windows_lock(_warm)
        self._ready = True
        where = "GPU" if self.device_name == "cuda" else "CPU"
        self.on_status(f"Ready on {where}. Choose a microphone, then press Start or Test.")

    def set_voice(self, voice_id: str) -> None:
        self.voice_id = voice_id

    def start_call(self, mic_index: int, cable_index: int, monitor_index: int | None = None) -> None:
        self._start(mic_index, cable_index, mode="call", monitor_index=monitor_index)

    def start_test(self, mic_index: int, headphones_index: int) -> None:
        self._test_done.clear()
        self._heard_speech = False
        self._start(mic_index, headphones_index, mode="test")

    def stop(self) -> None:
        self._running = False
        self._mode = "idle"
        self._phrase_q.put(None)
        self._close_streams()
        self._clear_playback()
        if self._ready:
            self.on_status("Stopped.")

    def wait_for_test(self, timeout: float = 20.0) -> bool:
        return self._test_done.wait(timeout)

    def _prepare_espeak(self) -> None:
        try:
            import espeakng_loader
            from phonemizer.backend.espeak.wrapper import EspeakWrapper

            EspeakWrapper.set_library(espeakng_loader.get_library_path())
            EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
        except Exception:
            library = Path(r"C:\Program Files\eSpeak NG\libespeak-ng.dll")
            if library.exists():
                os.environ["PHONEMIZER_ESPEAK_LIBRARY"] = str(library)

    def _start(
        self,
        mic_index: int,
        output_index: int,
        mode: str,
        monitor_index: int | None = None,
    ) -> None:
        if not self._ready:
            raise RuntimeError("Models are still loading.")
        if self._running:
            self.stop()
            time.sleep(0.15)

        self._mode = mode
        self._running = True
        self._clear_playback()
        while not self._capture_q.empty():
            try:
                self._capture_q.get_nowait()
            except queue.Empty:
                break
        while not self._phrase_q.empty():
            try:
                self._phrase_q.get_nowait()
            except queue.Empty:
                break

        mic_info = sd.query_devices(mic_index)
        out_info = sd.query_devices(output_index)
        self._mic_rate = int(mic_info["default_samplerate"]) or SAMPLE_RATE
        self._output_rate = int(out_info["default_samplerate"]) or 48000
        mic_channels = max(1, min(2, int(mic_info["max_input_channels"])))
        out_channels = max(1, min(2, int(out_info["max_output_channels"])))

        def on_input(indata, _frames, _time, status) -> None:
            if status:
                pass
            if not self._running:
                return
            self._capture_q.put(_to_mono(indata.copy()))

        def on_output(outdata, frames, _time, status) -> None:
            if status:
                pass
            chunk = self._read_playback(frames)
            outdata[:] = chunk.reshape(-1, 1)

        def on_monitor(outdata, frames, _time, status) -> None:
            if status:
                pass
            chunk = self._read_monitor(frames)
            outdata[:] = chunk.reshape(-1, 1)

        self._input_stream = sd.InputStream(
            device=mic_index,
            channels=mic_channels,
            samplerate=self._mic_rate,
            dtype="float32",
            blocksize=max(1, int(self._mic_rate * FRAME_MS / 1000)),
            callback=on_input,
        )
        self._output_stream = sd.OutputStream(
            device=output_index,
            channels=out_channels,
            samplerate=self._output_rate,
            dtype="float32",
            blocksize=max(1, int(self._output_rate * FRAME_MS / 1000)),
            callback=on_output,
        )

        self._collector = threading.Thread(target=self._collect_loop, daemon=True)
        self._worker = threading.Thread(target=self._convert_loop, daemon=True)
        self._input_stream.start()
        self._output_stream.start()

        if monitor_index is not None and monitor_index != output_index:
            monitor_info = sd.query_devices(monitor_index)
            self._monitor_rate = int(monitor_info["default_samplerate"]) or 48000
            monitor_channels = max(1, min(2, int(monitor_info["max_output_channels"])))
            self._monitor_stream = sd.OutputStream(
                device=monitor_index,
                channels=monitor_channels,
                samplerate=self._monitor_rate,
                dtype="float32",
                blocksize=max(1, int(self._monitor_rate * FRAME_MS / 1000)),
                callback=on_monitor,
            )
            self._monitor_stream.start()

        self._collector.start()
        self._worker.start()

        if mode == "test":
            self.on_status("Test: speak a short sentence, then pause. You will hear the US voice.")
        else:
            self.on_status(
                "LIVE. Meet microphone must be CABLE Output. Meet speakers must be Jabra, not any CABLE device."
            )

    def _collect_loop(self) -> None:
        pending = np.zeros(0, dtype=np.float32)
        speech = np.zeros(0, dtype=np.float32)
        voiced_ms = 0
        silence_ms = 0
        noise_floor = 0.01
        speaking = False
        frame_samples = max(1, int(self._mic_rate * FRAME_MS / 1000))

        while self._running:
            try:
                block = self._capture_q.get(timeout=0.1)
            except queue.Empty:
                continue
            pending = np.concatenate([pending, block])
            while pending.size >= frame_samples and self._running:
                frame = pending[:frame_samples]
                pending = pending[frame_samples:]
                rms = float(np.sqrt(np.mean(np.square(frame))) + 1e-8)
                if not speaking:
                    noise_floor = (0.95 * noise_floor) + (0.05 * rms)
                threshold = max(0.015, noise_floor * 3.2)
                is_voice = rms >= threshold

                if is_voice:
                    speaking = True
                    silence_ms = 0
                    voiced_ms += FRAME_MS
                    speech = np.concatenate([speech, frame])
                    self._heard_speech = True
                elif speaking:
                    silence_ms += FRAME_MS
                    speech = np.concatenate([speech, frame])
                    if silence_ms >= SILENCE_END_MS or voiced_ms >= MAX_SPEECH_MS:
                        if voiced_ms >= MIN_SPEECH_MS:
                            self._phrase_q.put(self._phrase_for_asr(speech))
                        speech = np.zeros(0, dtype=np.float32)
                        voiced_ms = 0
                        silence_ms = 0
                        speaking = False
                if speaking and voiced_ms >= MAX_SPEECH_MS:
                    self._phrase_q.put(self._phrase_for_asr(speech))
                    speech = np.zeros(0, dtype=np.float32)
                    voiced_ms = 0
                    silence_ms = 0
                    speaking = True

    def _convert_loop(self) -> None:
        while self._running:
            try:
                phrase = self._phrase_q.get(timeout=0.1)
            except queue.Empty:
                if self._mode == "test" and self._heard_speech and self._playback_idle() and self._phrase_q.empty():
                    # Wait a moment in case playback is still starting.
                    time.sleep(0.25)
                    if self._playback_idle() and self._phrase_q.empty() and self._capture_q.empty():
                        self._test_done.set()
                        self.stop()
                        self.on_status("Test finished. If it sounded right, press Start before your call.")
                        return
                continue
            if phrase is None:
                break
            try:
                self.on_status("Converting...")
                text = self._transcribe(phrase)
                if not text:
                    if self._mode == "call":
                        self.on_status("Live. In your calling app, set the microphone to CABLE Output.")
                    continue
                audio = _retry_windows_lock(lambda text=text: self._speak(text))
                if audio.size:
                    played = resample_audio(audio, TTS_RATE, self._output_rate)
                    with self._play_lock:
                        self._play_chunks.append(played)
                    if self._monitor_stream is not None:
                        monitored = resample_audio(audio, TTS_RATE, self._monitor_rate)
                        with self._monitor_lock:
                            self._monitor_chunks.append(monitored)
                if self._mode == "call" and self._running:
                    self.on_status("Live. In your calling app, set the microphone to CABLE Output.")
            except Exception as exc:
                self.on_status(f"Could not convert that phrase: {exc}")

        if self._mode == "test":
            self._test_done.set()

    def _phrase_for_asr(self, speech: np.ndarray) -> np.ndarray:
        if self._mic_rate == SAMPLE_RATE:
            return speech.copy()
        return resample_audio(speech, self._mic_rate, SAMPLE_RATE)

    def _transcribe(self, phrase: np.ndarray) -> str:
        assert self.whisper is not None
        audio = np.clip(phrase, -1.0, 1.0).astype(np.float32)
        segments, _info = self.whisper.transcribe(
            audio,
            language="en",
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
            without_timestamps=True,
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        return text

    def _speak(self, text: str) -> np.ndarray:
        assert self.tts is not None
        pieces: list[np.ndarray] = []
        for _gs, _ps, audio in self.tts(text, voice=self.voice_id, speed=1.05):
            if audio is None:
                continue
            pieces.append(np.asarray(audio, dtype=np.float32).reshape(-1))
        if not pieces:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(pieces)

    def _read_playback(self, frames: int) -> np.ndarray:
        out = np.zeros(frames, dtype=np.float32)
        filled = 0
        with self._play_lock:
            while filled < frames:
                if self._current_play is None:
                    if not self._play_chunks:
                        break
                    self._current_play = self._play_chunks.popleft()
                    self._play_offset = 0
                remain = self._current_play.size - self._play_offset
                take = min(remain, frames - filled)
                out[filled : filled + take] = self._current_play[self._play_offset : self._play_offset + take]
                self._play_offset += take
                filled += take
                if self._play_offset >= self._current_play.size:
                    self._current_play = None
                    self._play_offset = 0
        return out

    def _read_monitor(self, frames: int) -> np.ndarray:
        out = np.zeros(frames, dtype=np.float32)
        filled = 0
        with self._monitor_lock:
            while filled < frames:
                if self._current_monitor is None:
                    if not self._monitor_chunks:
                        break
                    self._current_monitor = self._monitor_chunks.popleft()
                    self._monitor_offset = 0
                remain = self._current_monitor.size - self._monitor_offset
                take = min(remain, frames - filled)
                out[filled : filled + take] = self._current_monitor[
                    self._monitor_offset : self._monitor_offset + take
                ]
                self._monitor_offset += take
                filled += take
                if self._monitor_offset >= self._current_monitor.size:
                    self._current_monitor = None
                    self._monitor_offset = 0
        return out

    def _playback_idle(self) -> bool:
        with self._play_lock:
            play_idle = self._current_play is None and not self._play_chunks
        with self._monitor_lock:
            monitor_idle = self._current_monitor is None and not self._monitor_chunks
        return play_idle and monitor_idle

    def _clear_playback(self) -> None:
        with self._play_lock:
            self._play_chunks.clear()
            self._current_play = None
            self._play_offset = 0
        with self._monitor_lock:
            self._monitor_chunks.clear()
            self._current_monitor = None
            self._monitor_offset = 0

    def _close_streams(self) -> None:
        for stream in (self._input_stream, self._output_stream, self._monitor_stream):
            if stream is None:
                continue
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self._input_stream = None
        self._output_stream = None
        self._monitor_stream = None
