"""Check the real position buttons without starting a broker worker."""
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock

from app import App


class PositionToolbarTests(unittest.TestCase):
    def test_actions_stay_above_table_when_resized(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        root.withdraw()
        root.attributes("-alpha", 0)
        ui = App.__new__(App)
        ui.root = root
        ui.bean_mode = False
        ui.masked_labels = []
        ui.init_position_ui_state()
        ui.position_tab = ttk.Frame(root)
        ui.position_tab.pack(fill="both", expand=True)
        ui.position_tab.columnconfigure(0, weight=1)
        ui.build_position_panel()
        ui.close_panel.grid()
        buttons = [*ui.close_buttons, ui.position_limit_btn, ui.flatten_btn, ui.position_protect_btn,
                   ui.position_refresh_btn, ui.cancel_btn, *ui.mid_close_buttons, ui.mid_flatten_btn, ui.reverse_btn]
        root.geometry("1220x650+20000+20000")
        root.deiconify()
        for width in (1220, 1020, 1220):
            root.geometry(f"{width}x650")
            root.update()
            for button in buttons:
                with self.subTest(width=width, button=button.cget("text")):
                    self.assertTrue(button.winfo_ismapped())
                    self.assertLessEqual(button.winfo_rootx() + button.winfo_width(), root.winfo_rootx() + width)
                    self.assertLessEqual(button.winfo_rooty() + button.winfo_height(), ui.pos_tree.winfo_rooty())
            self.assertEqual(ui.position_refresh_btn.winfo_rooty(), ui.close_buttons[0].winfo_rooty())
            self.assertLessEqual(ui.position_refresh_btn.winfo_rootx() + ui.position_refresh_btn.winfo_width(),
                                 ui.cancel_btn.winfo_rootx())

        ui.connected = True
        ui.status = ui.var("")
        ui.has_pending = Mock(return_value=False)
        ui.submit, ui.mutate = Mock(), Mock()
        ui.position_refresh_btn.invoke()
        ui.submit.assert_called_once_with("refresh_positions")
        ui.mutate.assert_not_called()
        ui.cancel_btn.invoke()
        ui.mutate.assert_called_once_with("cancel_own")
