"""Exercise real Tk mouse bindings on an invisible local positions table."""
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock

from position_selection import PositionBoxSelection
from test_app_state import controller


class PositionBoxTests(unittest.TestCase):
    def setUp(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        root.withdraw()
        root.attributes("-alpha", 0)
        root.geometry("400x260+20000+20000")
        self.root = root
        self.tree = ttk.Treeview(root, columns=("contract",), show="headings", selectmode="extended")
        self.tree.heading("contract", text="Contract")
        self.tree.pack(fill="both", expand=True)
        self.rows = [str(i) for i in range(1, 7)]
        for row in self.rows:
            self.tree.insert("", "end", iid=row, values=(row,))
        self.double_click = Mock()
        self.box = PositionBoxSelection(self.tree, self.double_click)
        root.deiconify()
        root.update()
        self.stamp = 10000

    def y(self, row):
        _, y, _, h = self.tree.bbox(str(row))
        return y + h // 2

    def mouse(self, sequence, x, y, state=0):
        self.stamp += 10
        self.tree.event_generate(sequence, x=x, y=y, state=state, time=self.stamp)
        self.root.update()

    def press(self, y, state=0):
        self.stamp += 1000
        self.mouse("<ButtonPress-1>", 40, y, state)

    def drag(self, start, end, state=0):
        self.press(start, state)
        self.mouse("<B1-Motion>", 90, end, state | 0x100)
        self.mouse("<ButtonRelease-1>", 90, end, state)

    def test_plain_drag_shows_outline_and_selects_only_intersected_rows(self):
        self.press(self.y(2))
        self.mouse("<B1-Motion>", 120, self.y(5), 0x100)
        self.assertEqual(self.tree.selection(), ("2", "3", "4", "5"))
        self.assertTrue(all(edge.winfo_ismapped() for edge in self.box.edges))
        self.mouse("<ButtonRelease-1>", 110, self.y(4))
        self.assertEqual(self.tree.selection(), ("2", "3", "4"))
        self.assertFalse(any(edge.winfo_ismapped() for edge in self.box.edges))
        self.double_click.assert_not_called()

    def test_drag_from_blank_then_ctrl_drag_adds_disjoint_group(self):
        blank = self.tree.winfo_height() - 14
        self.assertFalse(self.tree.identify_row(blank))
        self.drag(blank, self.y(5))
        self.drag(self.y(2), self.y(1), state=4)
        self.assertEqual(self.tree.selection(), ("1", "2", "5", "6"))
        self.drag(blank, blank - 10)
        self.assertEqual(self.tree.selection(), ())

    def test_native_clicks_and_double_click_after_drag(self):
        for row, state, expected in ((1, 0, ("1",)), (3, 1, ("1", "2", "3")), (2, 4, ("1", "3"))):
            self.press(self.y(row), state)
            self.mouse("<ButtonRelease-1>", 40, self.y(row), state)
            self.assertEqual(self.tree.selection(), expected)
        self.press(self.y(4))
        self.mouse("<ButtonRelease-1>", 40, self.y(4))
        self.mouse("<ButtonPress-1>", 40, self.y(4))
        self.mouse("<B1-Motion>", 45, self.y(6), 0x100)
        self.mouse("<ButtonRelease-1>", 45, self.y(6))
        self.double_click.assert_not_called()
        self.press(self.y(3))
        self.mouse("<ButtonRelease-1>", 40, self.y(3))
        self.mouse("<ButtonPress-1>", 40, self.y(3))
        self.mouse("<ButtonRelease-1>", 40, self.y(3))
        self.double_click.assert_called_once()

    def test_header_drag_does_not_change_selection(self):
        self.tree.selection_set("3")
        self.drag(8, self.y(4))
        self.assertEqual(self.tree.selection(), ("3",))

    def test_box_to_right_of_narrow_rows_hits_only_after_crossing_into_a_row(self):
        self.tree.column("contract", width=75, stretch=False)
        self.root.update()
        self.mouse("<ButtonPress-1>", 200, self.y(2))
        self.mouse("<B1-Motion>", 175, self.y(5), 0x100)
        self.assertEqual(self.tree.selection(), ())
        self.mouse("<ButtonRelease-1>", 50, self.y(5))
        self.assertEqual(self.tree.selection(), ("2", "3", "4", "5"))

    def test_empty_selection_stays_empty_after_single_position_quote_refresh(self):
        ui = controller()
        ui.pos_tree, ui.position_box = self.tree, self.box
        rows = [dict(conid=1, quantity=2)]
        ui.render_positions(rows)
        self.root.update()
        self.assertEqual(self.tree.selection(), ("1",))
        self.drag(self.tree.winfo_height() - 14, self.tree.winfo_height() - 30)
        ui.render_positions(rows)
        self.assertEqual(self.tree.selection(), ())

    def test_edge_scroll_includes_initial_and_newly_visible_rows(self):
        for i in range(7, 80):
            self.tree.insert("", "end", iid=str(i))
        self.root.update()
        self.press(self.y(2))
        end = self.tree.winfo_height() + 15
        self.mouse("<B1-Motion>", 90, end, 0x100)
        old = self.tree.selection()
        self.root.after(240, self.root.quit)
        self.root.mainloop()
        self.mouse("<ButtonRelease-1>", 90, end)
        self.assertGreater(self.tree.yview()[0], 0)
        self.assertEqual(self.tree.selection()[:len(old)], old)
        self.assertGreater(len(self.tree.selection()), len(old))
        self.assertIsNone(self.box.timer)

    def test_refresh_during_drag_preserves_ids_and_ends_drag_if_rows_change(self):
        ui = controller()
        ui.pos_tree, ui.position_box = self.tree, self.box
        rows = [dict(conid=int(i), quantity=2) for i in self.rows]
        self.press(self.y(2))
        self.mouse("<B1-Motion>", 50, self.y(4), 0x100)
        ui.render_positions(rows)
        self.assertTrue(self.box.dragging)
        ui.render_positions(rows[2:])
        self.assertFalse(self.box.dragging)
        self.mouse("<ButtonRelease-1>", 90, self.y(6))
        self.assertEqual(self.tree.selection(), ("3", "4"))
