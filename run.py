"""Launch the US Voice for Calls app."""

import ctypes
import sys

from app.main import main

_MUTEX = None


def _already_running() -> bool:
    global _MUTEX
    kernel32 = ctypes.windll.kernel32
    _MUTEX = kernel32.CreateMutexW(None, False, "Local\\USVoiceForCallsApp")
    return kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


if __name__ == "__main__":
    if _already_running():
        ctypes.windll.user32.MessageBoxW(
            None,
            "US Voice for Calls is already open. Close the extra window and use the one already running.",
            "US Voice for Calls",
            0x40,
        )
        sys.exit(0)
    main()
