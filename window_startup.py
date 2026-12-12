"""Show one composed first frame and restore an existing trading window on relaunch."""
import ctypes
from ctypes import wintypes
import sys


def activate_existing(identity):
    if sys.platform != "win32":
        return False
    user = ctypes.windll.user32
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def find(hwnd, _):
        if user.GetPropW(hwnd, identity):
            found.append(hwnd)
            return False
        return True
    user.EnumWindows(find, 0)
    if not found:
        return False
    hwnd = found[0]
    if user.IsIconic(hwnd):
        user.ShowWindow(hwnd, 9)
    popup = user.GetLastActivePopup(hwnd)
    user.SetForegroundWindow(popup if user.IsWindowVisible(popup) else hwnd)
    return True


def show_window(root, identity):
    root.update_idletasks()
    if sys.platform != "win32":
        root.deiconify()
        return
    user = ctypes.windll.user32
    hwnd = user.GetParent(root.winfo_id())
    # Let Tk map and paint its child windows before the compositor presents the window.
    cloak = ctypes.windll.dwmapi.DwmSetWindowAttribute
    value = wintypes.BOOL(True)
    cloaked = cloak(hwnd, 13, ctypes.byref(value), ctypes.sizeof(value)) == 0
    try:
        root.deiconify()
        root.update_idletasks()
        user.RedrawWindow(hwnd, None, None, 0x185)  # invalidate, erase, update now, include children
    finally:
        if cloaked:
            value.value = False
            cloak(hwnd, 13, ctypes.byref(value), ctypes.sizeof(value))
    user.SetPropW(hwnd, identity, 1)
