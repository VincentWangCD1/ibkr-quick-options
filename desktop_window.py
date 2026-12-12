"""Windows identity and initial size for the desktop window."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import sys


APP_ID = "VincentWangCD.QuickOptions.IBKR"
ICON = Path(__file__).with_name("assets") / "ib-options.ico"


def identify_process():
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))


def configure_window(root):
    left = top = 0
    right, bottom = root.winfo_screenwidth(), root.winfo_screenheight()
    if sys.platform == "win32":
        root.iconbitmap(default=str(ICON))
        root.iconbitmap(str(ICON))
        area = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):
            left, top, right, bottom = area.left, area.top, area.right, area.bottom
    # Keep the decorated window inside the work area at the current Tk DPI.
    available_w, available_h = right - left, bottom - top
    width = min(1220, max(1, available_w - 24))
    height = min(1300, max(1, available_h - 56))
    x = left + (available_w - width - 16) // 2
    y = top + (available_h - height - 40) // 2
    root.minsize(min(1020, width), min(760, height))
    root.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")

    # Windows may cascade the first mapped Tk window over the taskbar.
    def first_map(event):
        if event.widget is root:
            root.unbind("<Map>", binding)
            root.after_idle(keep_inside)

    def keep_inside():
        if (root.winfo_width(), root.winfo_height()) != (width, height):
            return
        cx, cy = root.winfo_rootx(), root.winfo_rooty()
        if cx < left or cy < top or cx + width > right or cy + height + 8 > bottom:
            root.geometry(f"+{max(0, x)}+{max(0, y)}")

    binding = root.bind("<Map>", first_map, add="+")
