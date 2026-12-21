import time
import numpy as np
import sounddevice as sd

devices = list(sd.query_devices())
cable_out = None
cable_in = None
for i, d in enumerate(devices):
    host = sd.query_hostapis(d["hostapi"])["name"]
    if "WASAPI" not in host:
        continue
    name = d["name"]
    if d["max_output_channels"] > 0 and name.startswith("CABLE Input"):
        cable_out = i
    if d["max_input_channels"] > 0 and name.startswith("CABLE Output"):
        cable_in = i

print("cable playback", cable_out, devices[cable_out]["name"], "max_out", devices[cable_out]["max_output_channels"])
print("cable record", cable_in, devices[cable_in]["name"], "max_in", devices[cable_in]["max_input_channels"])

# Play a short tone into the cable and record from the other side.
sr = 48000
duration = 0.6
t = np.linspace(0, duration, int(sr * duration), endpoint=False)
tone = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)

for channels in (2, int(devices[cable_out]["max_output_channels"])):
    print(f"\nTrying playback channels={channels}")
    recorded = []

    def callback(indata, frames, time_info, status):
        recorded.append(indata.copy())

    try:
        with sd.InputStream(device=cable_in, channels=min(2, devices[cable_in]["max_input_channels"]), samplerate=sr, dtype="float32", callback=callback):
            play = np.repeat(tone.reshape(-1, 1), channels, axis=1)
            sd.play(play, samplerate=sr, device=cable_out)
            sd.wait()
            time.sleep(0.2)
        audio = np.concatenate(recorded) if recorded else np.zeros((0, 1))
        rms = float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0
        print(f"  recorded_frames={audio.shape} rms={rms:.5f}")
    except Exception as exc:
        print("  FAILED:", type(exc).__name__, exc)
