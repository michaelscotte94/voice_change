import sounddevice as sd

print("default", sd.default.device)
print("hostapis:")
for i, api in enumerate(sd.query_hostapis()):
    print(f"  {i}: {api['name']} default_in={api['default_input_device']} default_out={api['default_output_device']}")
print("devices:")
for i, d in enumerate(sd.query_devices()):
    host = sd.query_hostapis(d["hostapi"])["name"]
    print(
        f"{i:2d} in={d['max_input_channels']} out={d['max_output_channels']} "
        f"sr={int(d['default_samplerate'])} [{host}] {d['name']}"
    )
