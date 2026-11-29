"""Presentation updates must keep the latest broker data and stable visible rows."""
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import Mock

from chain_view import OptionChainView
from test_app_state import Variable, controller


class OrderRefreshTests(unittest.TestCase):
    def test_refresh_keeps_selection_and_updates_only_changed_display_values(self):
        ui = controller()
        tree = ui.order_tree
        submitted = dict(order_id=7, client_id=1, quantity=2, filled=0, remaining=2,
                         status="Submitted", order_type="LMT", modifiable=True)
        completed = dict(submitted, order_id=8, filled=2, remaining=0, status="Filled")
        ui.render_orders([completed, submitted])
        self.assertEqual(tree.get_children(), ("1|7", "1|8"))
        tree.selection_set("1|7")
        tree.item = Mock(wraps=tree.item)
        tree.delete = Mock(wraps=tree.delete)
        tree.move = Mock(wraps=tree.move)
        ui.render_orders([completed, dict(submitted, modifiable=False)])
        self.assertFalse(ui.selected_order()["modifiable"])
        self.assertEqual(tree.selection(), ("1|7",))
        tree.item.assert_not_called()
        tree.delete.assert_not_called()
        tree.move.assert_not_called()
        ui.render_orders([completed, dict(submitted, filled=2, remaining=0, status="Filled")])
        self.assertEqual(tree.get_children(), ("1|8", "1|7"))
        self.assertEqual(tree.item.call_args.args, ("1|7",))
        self.assertFalse(ui.order_edit_ready())
        ui.order_filter = Variable("挂单")
        ui.render_orders([completed])
        self.assertEqual(tree.get_children(), ())
        self.assertEqual(ui.orders_by_id, {})
        self.assertEqual(ui.order_row_values, {})


class ChainPaintTests(unittest.TestCase):
    def test_repaint_tracks_visible_quotes_warnings_selection_and_hidden_updates(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        root.withdraw()
        root.attributes("-alpha", 0)
        root.geometry("900x360+20000+20000")
        view = OptionChainView(root)
        view.pack(fill="both", expand=True)
        records = {key: dict(strike=i, call={}, put={}) for i, key in enumerate(("a", "b"))}
        view.set_context(records)
        values = ("1", "2", "1.5", "实值", "100", "2", "3", "2.5", "虚值")
        for key in records:
            view.insert("", "end", key, values=values)
        root.deiconify()
        root.update()
        header = view.header.find_all()
        first = view.canvas.find_withtag("row-0")
        second = view.canvas.find_withtag("row-1")
        self.assertTrue(first and second and header)
        records["b"]["put"]["quote_type"] = "延迟行情"
        view.set_context(records)
        root.update()
        self.assertEqual(view.canvas.find_withtag("row-0"), first)
        self.assertNotEqual(view.canvas.find_withtag("row-1"), second)
        def texts(tag):
            return [view.canvas.itemcget(i, "text") for i in view.canvas.find_withtag(tag)
                    if view.canvas.type(i) == "text"]
        self.assertIn("!", texts("row-1"))
        view._click(SimpleNamespace(x=35, y=3))
        root.update()
        self.assertNotEqual(view.canvas.find_withtag("row-0"), first)
        view.pack_forget()
        root.update()
        view.item("a", values=("9.99", *values[1:]))
        root.update()
        self.assertNotIn("9.99", texts("row-0"))
        view.pack(fill="both", expand=True)
        root.update()
        self.assertIn("9.99", texts("row-0"))
        self.assertEqual(view.header.find_all(), header)
        view.delete("a", "b")
        root.update()
        self.assertFalse(view.canvas.find_withtag("row-0"))
        self.assertEqual(len(view.canvas.find_all()), 1)
