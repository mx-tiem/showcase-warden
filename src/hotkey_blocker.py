"""
hotkey_blocker.py – Blocks common escape hotkeys on Windows while the lock screen is active.

Uses a low-level keyboard hook (WH_KEYBOARD_LL) via ctypes to intercept:
  - Alt+Tab, Alt+Esc, Alt+F4
  - Win key (left & right)
  - Ctrl+Esc (Start menu)

NOTE: Ctrl+Alt+Del cannot be intercepted from user-space on modern Windows.
This is an accepted limitation of the overlay approach.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import sys
import threading
from typing import Optional

logger = logging.getLogger(__name__)

# Only functional on Windows
_IS_WINDOWS = sys.platform == "win32"

if _IS_WINDOWS:
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    # Constants
    WH_KEYBOARD_LL = 13
    WM_KEYDOWN = 0x0100
    WM_SYSKEYDOWN = 0x0104

    VK_TAB = 0x09
    VK_ESCAPE = 0x1B
    VK_F4 = 0x73
    VK_LWIN = 0x5B
    VK_RWIN = 0x5C

    # Callback type for the low-level keyboard hook
    HOOKPROC = ctypes.CFUNCTYPE(
        ctypes.wintypes.LPARAM,
        ctypes.c_int,
        ctypes.wintypes.WPARAM,
        ctypes.wintypes.LPARAM,
    )

    # Declare correct 64-bit-safe signatures for Win32 API calls.
    # Without these, ctypes defaults to c_int (32-bit) return types,
    # which truncates HMODULE / HHOOK pointers on 64-bit Python.
    kernel32.GetModuleHandleW.restype = ctypes.c_void_p
    kernel32.GetModuleHandleW.argtypes = [ctypes.wintypes.LPCWSTR]

    user32.SetWindowsHookExW.restype = ctypes.c_void_p
    user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int,       # idHook
        HOOKPROC,            # lpfn
        ctypes.c_void_p,     # hMod
        ctypes.wintypes.DWORD,  # dwThreadId
    ]

    user32.UnhookWindowsHookEx.restype = ctypes.wintypes.BOOL
    user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]

    user32.CallNextHookEx.restype = ctypes.wintypes.LPARAM
    user32.CallNextHookEx.argtypes = [
        ctypes.c_void_p,     # hhk
        ctypes.c_int,        # nCode
        ctypes.wintypes.WPARAM,
        ctypes.wintypes.LPARAM,
    ]

    user32.GetMessageW.restype = ctypes.wintypes.BOOL
    user32.GetMessageW.argtypes = [
        ctypes.POINTER(ctypes.wintypes.MSG),
        ctypes.wintypes.HWND,
        ctypes.wintypes.UINT,
        ctypes.wintypes.UINT,
    ]

    user32.PostThreadMessageW.restype = ctypes.wintypes.BOOL
    user32.PostThreadMessageW.argtypes = [
        ctypes.wintypes.DWORD,
        ctypes.wintypes.UINT,
        ctypes.wintypes.WPARAM,
        ctypes.wintypes.LPARAM,
    ]


class HotkeyBlocker:
    """Installs / removes a low-level keyboard hook to suppress escape hotkeys."""

    def __init__(self) -> None:
        self._hook_handle: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._active = False
        # prevent garbage collection of the callback
        self._hook_proc_ref: Optional[object] = None
        self._hook_ready = threading.Event()
        self._hook_ok = False

    # -- public -----------------------------------------------------------

    def install(self) -> None:
        """Start blocking hotkeys in a background thread."""
        if not _IS_WINDOWS:
            logger.info("Not on Windows – hotkey blocker is a no-op")
            return

        if self._active:
            return

        self._hook_ready.clear()
        self._hook_ok = False
        self._active = True
        self._thread = threading.Thread(target=self._hook_thread, daemon=True)
        self._thread.start()

        # Wait for the hook thread to report success or failure
        self._hook_ready.wait(timeout=5)
        if self._hook_ok:
            logger.info("Hotkey blocker installed")
        else:
            logger.error("Hotkey blocker failed to install – hook not active")
            self._active = False

    def uninstall(self) -> None:
        """Stop blocking hotkeys."""
        if not _IS_WINDOWS or not self._active:
            return

        self._active = False

        # Post WM_QUIT to the hook thread so its message loop exits cleanly
        if self._thread_id is not None:
            user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT

        if self._hook_handle is not None:
            user32.UnhookWindowsHookEx(self._hook_handle)
            self._hook_handle = None

        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

        self._thread_id = None
        logger.info("Hotkey blocker uninstalled")

    # -- private ----------------------------------------------------------

    def _hook_thread(self) -> None:
        """Run the Windows message loop that powers the hook."""
        self._thread_id = kernel32.GetCurrentThreadId()

        def _low_level_handler(
            n_code: int,
            w_param: int,
            l_param: int,
        ) -> int:
            if n_code >= 0 and self._active:
                # l_param points to KBDLLHOOKSTRUCT; first DWORD is vkCode
                vk_code = ctypes.cast(l_param, ctypes.POINTER(ctypes.wintypes.DWORD)).contents.value
                alt_down = ctypes.windll.user32.GetAsyncKeyState(0xA4) & 0x8000  # VK_LMENU

                # Block Win keys
                if vk_code in (VK_LWIN, VK_RWIN):
                    return 1

                # Block Alt+Tab, Alt+Esc, Alt+F4
                if alt_down and vk_code in (VK_TAB, VK_ESCAPE, VK_F4):
                    return 1

                # Block Ctrl+Esc
                ctrl_down = ctypes.windll.user32.GetAsyncKeyState(0xA2) & 0x8000  # VK_LCONTROL
                if ctrl_down and vk_code == VK_ESCAPE:
                    return 1

            return user32.CallNextHookEx(self._hook_handle, n_code, w_param, l_param)

        # Wrap in HOOKPROC and keep a reference so it isn't GC'd
        proc = HOOKPROC(_low_level_handler)
        self._hook_proc_ref = proc

        # Prime the thread's message queue before installing the hook
        msg = ctypes.wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

        # LL hooks don't load hMod, but SetWindowsHookExW still validates it.
        # GetModuleHandleW(None) can fail under pythonw.exe, so use user32.dll
        # which is guaranteed to be loaded already.
        h_mod = kernel32.GetModuleHandleW("user32.dll")

        self._hook_handle = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL,
            proc,
            h_mod,
            0,
        )

        if not self._hook_handle:
            logger.error("Failed to install keyboard hook (error %s)",
                         kernel32.GetLastError())
            self._hook_ok = False
            self._hook_ready.set()
            return

        self._hook_ok = True
        self._hook_ready.set()

        # Pump messages so the hook receives events
        while self._active:
            result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result in (0, -1):
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    # -- taskbar helpers (optional) ---------------------------------------

    @staticmethod
    def hide_taskbar() -> None:
        """Hide the Windows taskbar."""
        if not _IS_WINDOWS:
            return
        hwnd = user32.FindWindowW("Shell_TrayWnd", None)
        if hwnd:
            user32.ShowWindow(hwnd, 0)  # SW_HIDE

    @staticmethod
    def show_taskbar() -> None:
        """Restore the Windows taskbar."""
        if not _IS_WINDOWS:
            return
        hwnd = user32.FindWindowW("Shell_TrayWnd", None)
        if hwnd:
            user32.ShowWindow(hwnd, 5)  # SW_SHOW
