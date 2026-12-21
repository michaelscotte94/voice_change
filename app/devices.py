"""Windows audio device helpers."""

from __future__ import annotations

from dataclasses import dataclass

import sounddevice as sd


CABLE_INPUT_HINTS = ("cable input", "vb-audio virtual cable")
CABLE_OUTPUT_HINTS = ("cable output", "vb-audio virtual cable")
SKIP_INPUT_HINTS = ("cable output", "stereo mix", "what u hear", "loopback")


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    hostapi: str
    max_input_channels: int
    max_output_channels: int
    default_samplerate: float

    @property
    def label(self) -> str:
        return self.name


def _hostapi_name(index: int) -> str:
    try:
        return str(sd.query_hostapis(index)["name"])
    except Exception:
        return ""


def list_devices() -> list[AudioDevice]:
    devices: list[AudioDevice] = []
    for index, info in enumerate(sd.query_devices()):
        devices.append(
            AudioDevice(
                index=index,
                name=str(info["name"]),
                hostapi=_hostapi_name(int(info["hostapi"])),
                max_input_channels=int(info["max_input_channels"]),
                max_output_channels=int(info["max_output_channels"]),
                default_samplerate=float(info["default_samplerate"]),
            )
        )
    return devices


def _prefer_wasapi(devices: list[AudioDevice]) -> list[AudioDevice]:
    wasapi = [d for d in devices if "wasapi" in d.hostapi.lower()]
    return wasapi or devices


def list_microphones() -> list[AudioDevice]:
    inputs = [
        d
        for d in _prefer_wasapi(list_devices())
        if d.max_input_channels > 0
        and not any(hint in d.name.lower() for hint in SKIP_INPUT_HINTS)
    ]
    # Deduplicate by name, keeping the first WASAPI entry.
    seen: set[str] = set()
    unique: list[AudioDevice] = []
    for device in inputs:
        key = device.name.lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(device)
    return unique


def find_cable_input() -> AudioDevice | None:
    outputs = [
        d
        for d in _prefer_wasapi(list_devices())
        if d.max_output_channels > 0
        and any(hint in d.name.lower() for hint in CABLE_INPUT_HINTS)
        and "16ch" not in d.name.lower()
    ]
    return outputs[0] if outputs else None


def find_cable_output() -> AudioDevice | None:
    inputs = [
        d
        for d in _prefer_wasapi(list_devices())
        if d.max_input_channels > 0
        and any(hint in d.name.lower() for hint in CABLE_OUTPUT_HINTS)
        and "16ch" not in d.name.lower()
    ]
    return inputs[0] if inputs else None


def default_headphones() -> AudioDevice | None:
    devices = _prefer_wasapi(list_devices())
    outputs = [d for d in devices if d.max_output_channels > 0]
    preferred = [
        d
        for d in outputs
        if any(token in d.name.lower() for token in ("jabra", "headphone", "headset", "speaker"))
        and "cable" not in d.name.lower()
        and "nvidia" not in d.name.lower()
    ]
    if preferred:
        return preferred[0]
    try:
        default_index = sd.default.device[1]
        for device in outputs:
            if device.index == default_index and "cable" not in device.name.lower():
                return device
    except Exception:
        pass
    for device in outputs:
        if "cable" not in device.name.lower() and "nvidia" not in device.name.lower():
            return device
    return outputs[0] if outputs else None


def default_microphone(mics: list[AudioDevice] | None = None) -> AudioDevice | None:
    mics = mics if mics is not None else list_microphones()
    if not mics:
        return None
    for mic in mics:
        if "jabra" in mic.name.lower():
            return mic
    try:
        default_index = sd.default.device[0]
        for mic in mics:
            if mic.index == default_index:
                return mic
    except Exception:
        pass
    return mics[0]
