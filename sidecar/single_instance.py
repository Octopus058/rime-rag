"""Windows named-mutex single-instance guard for rime_rag Sidecar."""
from __future__ import annotations

import ctypes
import sys

ERROR_ALREADY_EXISTS = 183


class SingleInstanceLock:
    """Acquires an OS-level named mutex so only one Sidecar daemon runs per user."""

    def __init__(self, name: str = "Local\\rime_rag_sidecar_singleton") -> None:
        self.name = name
        self._handle: int | None = None
        self.already_running: bool = False

    def acquire(self) -> bool:
        """Return True if this process owns the lock, False if another instance is running."""
        if sys.platform != "win32":
            return True
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
        kernel32.CreateMutexW.restype = ctypes.c_void_p

        handle = kernel32.CreateMutexW(None, False, self.name)
        err = ctypes.get_last_error()
        if not handle:
            return True

        self._handle = int(handle)
        if err == ERROR_ALREADY_EXISTS:
            self.already_running = True
            self.release()
            return False
        return True

    def release(self) -> None:
        if sys.platform != "win32" or not self._handle:
            return
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel32.CloseHandle.restype = ctypes.c_bool
        kernel32.CloseHandle(ctypes.c_void_p(self._handle))
        self._handle = None

    def __enter__(self) -> "SingleInstanceLock":
        self.acquire()
        return self

    def __exit__(self, *_args: object) -> None:
        self.release()
