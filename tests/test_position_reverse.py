"""Offline order and selection regressions for one-click reversals."""
import queue
import unittest
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from app import Worker
from core import ValidationError, select_strike
from demo_broker import DemoBroker
from ib_broker import BrokerError, IBBroker
from position_reverse import band_from_order_ref, held_band, strike_band
from tests.test_app_state import controller, Variable


class ReverseSelectionTests(unittest.TestCase):
    def setUp(self):
        self.b = DemoBroker()
        self.b.connect()
        self.worker = Worker(queue.Queue(), queue.Queue())
        self.worker.broker = self.b
        self.expiry = self.b.expirations("SPY")[0]

    def open(self, symbol="SPY", right="C", percent=15, **settings):
        args = dict(symbol=symbol, right=right, expiry=self.expiry, percent=percent, moneyness="ATM", depth=1)
        preview = self.b.preview({**args, **settings})
        order = self.b.buy(preview["token"])
        self.assertTrue(order["status"].startswith("Filled"))
        return dict(conid=order["conid"], quantity=self.b._positions[order["conid"]]["quantity"])

    def reverse(self, items, percent=45):
        return self.worker.execute_broker("reverse_position", dict(items=items, sizing=dict(percent=percent, rounding_mode="floor")))

    def test_opening_atm_call_mirrors_to_new_atm_put_and_sides_round_trip(self):
        call = self.open()
        with patch.object(DemoBroker, "_spot", return_value=Decimal("605.4")):
            put = self.reverse([call])["entries"][0]
            self.assertEqual((put["right"], put["strike"], put["expiry"], put["trading_class"]),
                             ("P", 605, self.expiry, "SPY"))
            self.assertGreater(put["quantity"], call["quantity"])
            back = self.reverse([dict(conid=put["conid"], quantity=put["quantity"])])["entries"][0]
            self.assertEqual((back["right"], back["strike"]), ("C", 605))

    def test_itm_put_depth_is_preserved_after_move(self):
        put = self.open(right="P", moneyness="ITM", depth=2, percent=60)
        with patch.object(DemoBroker, "_spot", return_value=Decimal("604.2")):
            call = self.reverse([put], percent=100)["entries"][0]
        self.assertEqual((call["right"], call["strike"]), ("C", 603))

    def test_external_or_mixed_entry_uses_live_source_depth(self):
        for mixed in (False, True):
            with self.subTest(mixed=mixed):
                self.setUp()
                if mixed:
                    self.open()
                item = self.open(selection_mode="strike", strike=600)
                self.assertIsNone(self.b.reverse_entry_band(item["conid"], item["quantity"]))
                with patch.object(DemoBroker, "_spot", return_value=Decimal("602.4")):
                    order = self.reverse([item], percent=100)["entries"][0]
                self.assertEqual((order["right"], order["strike"], order["entry_band"]), ("P", 605, ("ITM", 3)))

    def test_original_stop_is_cancelled_and_unselected_position_untouched(self):
        call = self.open()
        other = self.open("QQQ")
        stop = self.b.close(call["conid"], 100, dict(type="STP", stop_price=.10, tif="DAY"))
        self.reverse([dict(call, protection_id=stop["order_id"])])
        self.assertNotIn(call["conid"], self.b._positions)
        self.assertNotIn(stop["order_id"], self.b._pending_exits)
        self.assertEqual(self.b._positions[other["conid"]]["quantity"], other["quantity"])

    def test_two_selections_use_one_post_close_budget(self):
        items = [self.open(), self.open("QQQ")]
        with patch.object(self.b, "preview", wraps=self.b.preview) as previews, \
             patch.object(self.b, "reverse_refresh_cash", wraps=self.b.reverse_refresh_cash) as refresh:
            starting_cash = float(self.b._available_cash())
            result = self.reverse(items, percent=50)
        self.assertEqual([o["action"] for o in self.b._orders], ["BUY","BUY","SELL","SELL","BUY","BUY"])
        after_close = starting_cash + sum(o["quantity"] * (100 * o["avg_fill_price"] - 1) for o in result["closes"])
        self.assertAlmostEqual(result["budget"], after_close * .5)
        amounts = [c.args[0]["cash_amount"] for c in previews.call_args_list if "cash_amount" in c.args[0]]
        self.assertEqual(amounts, [result["budget"] / 2] * 2)
        refresh.assert_called_once()
        self.assertEqual(len(result["entries"]), 2)

    def test_reject_invalid_selection_or_percent_before_any_close(self):
        first = self.open()
        cases = [([first, first], 50), ([first, dict(conid=1, quantity=-1)], 50),
                 ([dict(first, quantity=999)], 50), ([first], 0), ([first], float("nan"))]
        for items, percent in cases:
            with self.subTest(items=items, percent=percent), self.assertRaises(ValueError):
                self.reverse(items, percent)
        self.assertEqual(len(self.b._orders), 1)

    def test_timeout_or_partial_close_never_opens_any_opposite(self):
        items = [self.open(), self.open("QQQ")]
        with patch.object(self.b, "wait_reverse_flat", side_effect=[None, ValidationError("partial")]), \
             self.assertRaisesRegex(ValueError, "1/2"):
            self.reverse(items)
        self.assertEqual([o["action"] for o in self.b._orders], ["BUY", "BUY", "SELL", "SELL"])

    def test_shutdown_after_close_stops_the_entry(self):
        item = self.open()
        with patch.object(self.b, "wait_reverse_flat", side_effect=lambda *args: self.worker.stop_position_actions.set()), \
             self.assertRaises(ValueError):
            self.reverse([item])
        self.assertEqual([o["action"] for o in self.b._orders], ["BUY", "SELL"])

    def test_insufficient_cash_after_close_never_submits_an_entry(self):
        item = self.open()
        with patch.object(self.b, "reverse_refresh_cash", return_value=1), self.assertRaisesRegex(ValueError, "不足一张"):
            self.reverse([item])
        self.assertEqual([o["action"] for o in self.b._orders], ["BUY", "SELL"])

    def test_multi_close_uses_each_selected_quantity_only(self):
        items = [self.open(percent=50), self.open("QQQ", percent=60)]
        untouched = self.open("XSP", percent=60)
        results = self.worker.execute_broker("close_selection", dict(items=items, percent=50))
        self.assertEqual([o["quantity"] for o in results], [max(1, i["quantity"] // 2) for i in items])
        self.assertEqual(self.b._positions[untouched["conid"]]["quantity"], untouched["quantity"])

    def test_seller_remains_closeable_in_mixed_selection(self):
        self.b._cash = Decimal("5000")
        call = self.open()
        short = self.open("QQQ", "P", open_action="SELL", seller_quantity=1)
        with self.assertRaises(ValueError):
            self.reverse([call, short])
        orders = self.worker.execute_broker("close_selection", dict(items=[call, short], percent=100))
        self.assertEqual([o["action"] for o in orders], ["SELL", "BUY"])
        self.assertFalse(self.b._positions)

    def test_selected_midpoint_closes_price_each_side_and_block_repeat_orders(self):
        self.b._cash = Decimal("5000")
        long = self.open(percent=45)
        short = self.open("QQQ", "P", percent=50, open_action="SELL", seller_quantity=2)
        other = self.open("XSP")
        args = dict(items=[long, short], percent=50, order_mode="MID")
        quote = (Decimal("600"), Decimal("1.00"), Decimal("1.05"))
        with patch.object(self.b, "_quote", return_value=quote):
            orders = self.worker.execute_broker("close_selection", args)
            self.assertEqual([(o["conid"], o["action"], o["quantity"], float(o["limit_price"])) for o in orders],
                             [(long["conid"], "SELL", long["quantity"] // 2, 1.03),
                              (short["conid"], "BUY", 1, 1.02)])
            self.assertTrue(all(o["order_type"] == "LMT" and o["price_mode"] == "MID" and o["remaining"] > 0
                                for o in orders))
            with self.assertRaisesRegex(ValueError, "0/2"):
                self.worker.execute_broker("close_selection", args)
        self.assertEqual(self.b._positions[other["conid"]]["quantity"], other["quantity"])

    def test_symbol_midpoint_closes_both_rights_without_touching_other_symbol_stop(self):
        call = self.open()
        put = self.open(right="P")
        other = self.open("QQQ")
        spec = dict(type="STP", stop_price=.10, tif="DAY")
        own_stop = self.b.close(call["conid"], 100, spec)
        other_stop = self.b.close(other["conid"], 100, spec)
        orders = self.worker.execute_broker("close_symbol_midpoint", dict(symbol="SPY"))
        self.assertEqual({(o["conid"], o["quantity"], o["price_mode"]) for o in orders},
                         {(call["conid"], call["quantity"], "MID"), (put["conid"], put["quantity"], "MID")})
        self.assertNotIn(own_stop["order_id"], self.b._pending_exits)
        self.assertIn(other_stop["order_id"], self.b._pending_exits)

    def test_ui_preserves_multiselect_and_sends_only_selected_ids(self):
        ui = controller()
        rows = [dict(conid=n, quantity=2) for n in (11, 22, 33)]
        ui.render_positions(rows)
        ui.pos_tree.selected = ("11", "33")
        ui.render_positions(rows[::-1])
        self.assertEqual(ui.pos_tree.selection(), ("11", "33"))
        self.assertFalse(ui.selected_position())
        ui.mutate = Mock()
        ui.cap, ui.fee, ui.min_fee, ui.slippage = map(Variable, ("999", "1", "1", "5"))
        ui.percent_input.set("35")
        ui.reverse_selected()
        items = ui.selection_items()
        self.assertEqual([i["conid"] for i in items], [11, 33])
        args, kwargs = ui.mutate.call_args
        self.assertEqual((args, kwargs["items"], kwargs["sizing"]["percent"]), (("reverse_position",), items, 35))
        ui.close_selected(25)
        ui.mutate.assert_called_with("close_selection", items=items, percent=25)
        for selection in (("11", "33"), ("22",)):
            ui.pos_tree.selected = selection
            for percent in (25, 50, 100):
                ui.close_selected(percent, "MID")
                ui.mutate.assert_called_with("close_selection", items=ui.selection_items(), percent=percent, order_mode="MID")
        ui.active_symbol, ui.pending_symbol = "SPY", False
        ui.close_active_symbol("MID")
        ui.mutate.assert_called_with("close_symbol_midpoint", symbol="SPY")
        ui.mutate.reset_mock()
        ui.pending_symbol = True
        ui.close_active_symbol("MID")
        ui.mutate.assert_not_called()


class ReverseIBConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.b = IBBroker.__new__(IBBroker)
        self.b.account, self.b.client_id = "TEST", 31
        self.b.ib, self.b._require, self.b._position_records = Mock(), Mock(), Mock(return_value=[])
        contract = NS(conId=7)
        order = NS(action="SELL", account="TEST", clientId=31, orderId=4, permId=1, orderRef="QOPT1:test")
        self.fill = NS(contract=contract, execution=NS(acctNumber="TEST", side="SLD", shares=3, permId=1, execId="A.01"))
        self.trade = NS(contract=contract, order=order, orderStatus=NS(status="Filled", remaining=0, filled=3), fills=[self.fill])
        self.b.ib.trades.return_value = [self.trade]
        self.result = dict(quantity=3, order_id=4, order_ref=order.orderRef)

    def test_requires_matching_execution_and_signed_flat_position(self):
        self.b.wait_reverse_flat(7, self.result, lambda: None)
        self.b._position_records.assert_called_once_with(fresh=True, include_short=True)
        for field, value in (("acctNumber", "OTHER"), ("permId", 12), ("side", "BOT"), ("shares", 2), ("execId", "")):
            with patch.object(self.fill.execution, field, value), \
                 patch("ib_broker.time.monotonic", side_effect=[0, 0, 16]), self.assertRaises(BrokerError):
                self.b.wait_reverse_flat(7, self.result, lambda: None)
        self.b._position_records.return_value = [NS(contract=NS(conId=7), position=-1)]
        with patch("ib_broker.time.monotonic", side_effect=[0, 0, 16]), self.assertRaises(BrokerError):
            self.b.wait_reverse_flat(7, self.result, lambda: None)

    def test_rejected_order_or_unrelated_local_order_never_counts_as_a_fill(self):
        self.trade.orderStatus.status = "Cancelled"
        with self.assertRaises(BrokerError):
            self.b.wait_reverse_flat(7, self.result, lambda: None)
        self.trade.order.clientId = 8
        with self.assertRaises(BrokerError):
            self.b.wait_reverse_flat(7, self.result, lambda: None)

    def test_band_only_trusted_for_current_cycle(self):
        entries = [dict(action="BUY", quantity=4, entry_band=("ITM", 3)), dict(action="SELL", quantity=4),
                   dict(action="BUY", quantity=2, entry_band=("ATM", 1))]
        self.assertEqual(held_band(entries, 2), ("ATM", 1))
        self.assertIsNone(held_band(entries, 3))
        self.assertEqual(band_from_order_ref("QOPT1:ITM2:" + "a" * 16), ("ITM", 2))
        self.assertEqual(band_from_order_ref("QOPT1:ATM1:" + "a" * 16 + ":replace:01234567"), ("ATM", 1))
        self.assertIsNone(band_from_order_ref("QOPT1:" + "a" * 16))
        for right in ("C", "P"):
            for strike in (91, 99, 102, 104):
                band = strike_band([91, 99, 102, 104], 100.5, right, strike)
                self.assertEqual(select_strike([91, 99, 102, 104], 100.5, right, *band), strike)
