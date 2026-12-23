"""Win32 SendInput(VK_F24) notifier to nudge Rime Weasel into refreshing candidates."""
from __future__ import annotations

import ctypes
import logging
import sys

logger = logging.getLogger(__name__)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_F24 = 0x87


if sys.platform == "win32":
    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_uint32),
            ("dwFlags", ctypes.c_uint32),
            ("time", ctypes.c_uint32),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_uint16),
            ("wScan", ctypes.c_uint16),
            ("dwFlags", ctypes.c_uint32),
            ("time", ctypes.c_uint32),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", ctypes.c_uint32),
            ("wParamL", ctypes.c_uint16),
            ("wParamH", ctypes.c_uint16),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", _MOUSEINPUT),
            ("ki", _KEYBDINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.c_uint32),
            ("union", _INPUT_UNION),
        ]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _SendInput = _user32.SendInput
    _SendInput.argtypes = (ctypes.c_uint, ctypes.POINTER(_INPUT), ctypes.c_int)
    _SendInput.restype = ctypes.c_uint


def trigger_f24_wakeup() -> bool:
    """Send a synthetic VK_F24 press+release so Rime's Lua processor refreshes UI."""
    if sys.platform != "win32":
        return False
    try:
        events = (_INPUT * 2)()
        events[0].type = INPUT_KEYBOARD
        events[0].union.ki = _KEYBDINPUT(wVk=VK_F24, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
        events[1].type = INPUT_KEYBOARD
        events[1].union.ki = _KEYBDINPUT(
            wVk=VK_F24, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
        )
        sent = _SendInput(2, events, ctypes.sizeof(_INPUT))
        if sent != 2:
            err = ctypes.get_last_error()
            logger.debug("SendInput(VK_F24) sent=%s last_error=%s (likely UIPI)", sent, err)
            return False
        return True
    except Exception:
        logger.exception("Failed to send VK_F24 wakeup")
        return False
