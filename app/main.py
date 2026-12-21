"""Dead-simple desktop window for the call voice app."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from tkinter import ttk

from app.devices import (
    default_headphones,
    default_microphone,
    find_cable_input,
    find_cable_output,
    list_microphones,
)
from app.engine import VoiceEngine

VOICES = [
    ("US Female — Heart", "af_heart"),
    ("US Female — Bella", "af_bella"),
    ("US Female — Sarah", "af_sarah"),
    ("US Male — Adam", "am_adam"),
    ("US Male — Michael", "am_michael"),
]


class VoiceApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("US Voice for Calls")
        self.geometry("520x560")
        self.minsize(480, 520)
        self.configure(bg="#111827")

        self.engine = VoiceEngine(on_status=self._set_status_threadsafe)
        self.mics = []
        self.mic_var = tk.StringVar()
        self.voice_var = tk.StringVar(value=VOICES[0][0])
        self.status_var = tk.StringVar(value="Starting...")
        self.call_live = False

        self._build()
        self.after(100, self._refresh_devices)
        threading.Thread(target=self._load_models, daemon=True).start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build(self) -> None:
        pad = {"padx": 24, "pady": 8}
        title = tk.Label(
            self,
            text="US Voice for Calls",
            font=("Segoe UI", 22, "bold"),
            fg="#F9FAFB",
            bg="#111827",
        )
        title.pack(pady=(22, 4))
        subtitle = tk.Label(
            self,
            text="Speak normally. The other person hears a natural US voice.",
            font=("Segoe UI", 10),
            fg="#D1D5DB",
            bg="#111827",
        )
        subtitle.pack(pady=(0, 16))

        form = tk.Frame(self, bg="#111827")
        form.pack(fill="x", **pad)

        tk.Label(form, text="Microphone", fg="#E5E7EB", bg="#111827", font=("Segoe UI", 10)).pack(anchor="w")
        self.mic_menu = ttk.Combobox(form, textvariable=self.mic_var, state="readonly", font=("Segoe UI", 11))
        self.mic_menu.pack(fill="x", pady=(4, 12))

        tk.Label(form, text="US voice", fg="#E5E7EB", bg="#111827", font=("Segoe UI", 10)).pack(anchor="w")
        self.voice_menu = ttk.Combobox(
            form,
            textvariable=self.voice_var,
            values=[label for label, _voice in VOICES],
            state="readonly",
            font=("Segoe UI", 11),
        )
        self.voice_menu.pack(fill="x", pady=(4, 8))
        self.voice_menu.bind("<<ComboboxSelected>>", self._on_voice_change)

        self.start_btn = tk.Button(
            self,
            text="Start",
            font=("Segoe UI", 20, "bold"),
            bg="#2563EB",
            fg="white",
            activebackground="#1D4ED8",
            activeforeground="white",
            relief="flat",
            height=2,
            command=self._toggle_call,
            state="disabled",
        )
        self.start_btn.pack(fill="x", padx=24, pady=(18, 10))

        self.test_btn = tk.Button(
            self,
            text="Test my voice",
            font=("Segoe UI", 12, "bold"),
            bg="#374151",
            fg="white",
            activebackground="#4B5563",
            activeforeground="white",
            relief="flat",
            height=2,
            command=self._run_test,
            state="disabled",
        )
        self.test_btn.pack(fill="x", padx=24, pady=(0, 12))

        self.status_label = tk.Label(
            self,
            textvariable=self.status_var,
            font=("Segoe UI", 10),
            fg="#FDE68A",
            bg="#111827",
            wraplength=460,
            justify="left",
        )
        self.status_label.pack(fill="x", padx=24, pady=(8, 8))

        hint = (
            "Google Meet settings:\n"
            "Microphone = CABLE Output (VB-Audio Virtual Cable)\n"
            "Speakers = Speaker (Jabra Evolve2 30 SE)\n"
            "Do not choose CABLE In 16ch as speakers.\n"
            "Press Start in this app before you talk. You will still hear\n"
            "your own original voice in the headset; the other person hears the US voice."
        )
        tk.Label(
            self,
            text=hint,
            font=("Segoe UI", 9),
            fg="#9CA3AF",
            bg="#111827",
            justify="left",
        ).pack(fill="x", padx=24, pady=(4, 16))

        refresh = tk.Button(
            self,
            text="Refresh microphones",
            font=("Segoe UI", 9),
            bg="#111827",
            fg="#93C5FD",
            relief="flat",
            command=self._refresh_devices,
        )
        refresh.pack(pady=(0, 12))

    def _load_models(self) -> None:
        try:
            self.engine.load_models()
            self.after(0, self._models_ready)
        except Exception as exc:
            self._set_status_threadsafe(f"Could not load models: {exc}")

    def _models_ready(self) -> None:
        self.start_btn.configure(state="normal")
        self.test_btn.configure(state="normal")
        self._refresh_devices()

    def _refresh_devices(self) -> None:
        self.mics = list_microphones()
        labels = [mic.label for mic in self.mics]
        self.mic_menu["values"] = labels
        chosen = default_microphone(self.mics)
        if chosen and (self.mic_var.get() not in labels):
            self.mic_var.set(chosen.label)
        elif labels and not self.mic_var.get():
            self.mic_var.set(labels[0])

        cable_in = find_cable_input()
        cable_out = find_cable_output()
        if self.engine.ready and not self.call_live:
            if cable_in and cable_out:
                self.status_var.set("Ready. Press Test my voice, then Start before your call.")
            else:
                self.status_var.set(
                    "Virtual cable not found. Run Install.bat, then reboot, then open this app again."
                )

    def _selected_mic(self):
        label = self.mic_var.get()
        for mic in self.mics:
            if mic.label == label:
                return mic
        return None

    def _selected_voice_id(self) -> str:
        label = self.voice_var.get()
        for name, voice_id in VOICES:
            if name == label:
                return voice_id
        return "af_heart"

    def _on_voice_change(self, _event=None) -> None:
        self.engine.set_voice(self._selected_voice_id())

    def _toggle_call(self) -> None:
        if self.call_live:
            self.engine.stop()
            self.call_live = False
            self.start_btn.configure(text="Start", bg="#2563EB")
            self.test_btn.configure(state="normal")
            return

        mic = self._selected_mic()
        cable = find_cable_input()
        headphones = default_headphones()
        if mic is None:
            self.status_var.set("Choose a microphone first.")
            return
        if cable is None:
            self.status_var.set("Install VB-CABLE first, reboot, then click Refresh microphones.")
            return
        self.engine.set_voice(self._selected_voice_id())
        try:
            monitor_index = headphones.index if headphones is not None else None
            self.engine.start_call(mic.index, cable.index, monitor_index=monitor_index)
        except Exception as exc:
            self.status_var.set(f"Could not start: {exc}")
            return
        self.call_live = True
        self.start_btn.configure(text="Stop", bg="#DC2626")
        self.test_btn.configure(state="disabled")

    def _run_test(self) -> None:
        if self.call_live:
            return
        mic = self._selected_mic()
        headphones = default_headphones()
        if mic is None:
            self.status_var.set("Choose a microphone first.")
            return
        if headphones is None:
            self.status_var.set("No speakers or headphones found for the test.")
            return
        self.engine.set_voice(self._selected_voice_id())
        self.start_btn.configure(state="disabled")
        self.test_btn.configure(state="disabled")
        try:
            self.engine.start_test(mic.index, headphones.index)
        except Exception as exc:
            self.status_var.set(f"Could not start the test: {exc}")
            self.start_btn.configure(state="normal")
            self.test_btn.configure(state="normal")
            return

        def waiter() -> None:
            self.engine.wait_for_test(25)
            if self.engine.running:
                self.engine.stop()
            self.after(0, self._test_finished)

        threading.Thread(target=waiter, daemon=True).start()

    def _test_finished(self) -> None:
        if not self.call_live:
            self.start_btn.configure(state="normal")
            self.test_btn.configure(state="normal")

    def _set_status_threadsafe(self, message: str) -> None:
        self.after(0, lambda: self.status_var.set(message))

    def _on_close(self) -> None:
        try:
            self.engine.stop()
        except Exception:
            pass
        self.destroy()


def main() -> None:
    app = VoiceApp()
    app.mainloop()


if __name__ == "__main__":
    sys.exit(main())
