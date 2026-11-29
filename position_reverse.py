"""Position actions executed serially on the existing broker worker."""
import re

from core import ValidationError, decimal_value, select_strike, size_order


def strike_band(strikes, spot, right, strike):
    """Inverse of select_strike; nearest strike uses the same ATM tie break."""
    ladder = sorted(set(strikes))
    if strike not in ladder:
        raise ValidationError("原行权价不在当前合约链中。")
    if select_strike(ladder, spot, right, "ATM") == strike:
        return "ATM", 1
    higher = strike > spot
    kind = "OTM" if (right == "C") == higher else "ITM"
    side = [s for s in ladder if (s > spot if higher else s < spot)]
    side.sort(reverse=not higher)
    return kind, side.index(strike) + 1


def opening_band(settings, plan):
    mode = settings.get("selection_mode", "depth")
    if mode == "budget" and plan.get("budget_rank"):
        return "OTM", int(plan["budget_rank"])
    if mode == "depth" and not plan.get("add_method") and settings.get("moneyness") in ("ATM", "ITM", "OTM"):
        kind = settings["moneyness"]
        return kind, 1 if kind == "ATM" else int(settings.get("depth", 4))
    return None


def band_from_order_ref(ref):
    match = re.fullmatch(r"QOPT1:(ATM|ITM|OTM)([1-9][0-9]*):[0-9a-f]{16}(?::replace:[0-9a-f]{8})?", str(ref))
    return (match[1], int(match[2])) if match else None


def held_band(rows, held):
    """Only trust a single known entry band for the current signed position cycle."""
    net = 0
    bands = set()
    for row in rows:
        delta = row["quantity"] if row["action"] == "BUY" else -row["quantity"]
        if not delta:
            continue
        after = net + delta
        if net * after <= 0:
            bands.clear()
        if after * delta > 0:
            bands.add(tuple(row.get("entry_band") or ()))
        net = after
    if net == held and len(bands) == 1:
        band = next(iter(bands))
        return band or None
    return None


def selected_close_preview(broker, item, percent, order_mode="MKT"):
    preview = broker.preview_close(item["conid"], percent, order_mode=order_mode,
                                   protection_id=item.get("protection_id"))
    if preview["position_quantity"] != item["quantity"] or not item["quantity"]:
        raise ValidationError("选中持仓的方向或张数已变化，请重新选择。")
    return preview


def close_selection(broker, items, percent, check_active, order_mode="MKT"):
    results = []
    for item in items:
        try:
            check_active()
            preview = selected_close_preview(broker, item, percent, order_mode)
            check_active()
            order = broker.close_confirm(preview["token"])
            results.append(order)
            if order["status"].split()[0] in ("Inactive", "Cancelled", "ApiCancelled", "UNKNOWN"):
                raise ValidationError(str(order["status"]))
        except Exception as exc:
            raise ValidationError(f"批量平仓已返回 {len(results)}/{len(items)} 笔；停止后续提交。{exc}") from exc
    return results


def close_symbol_midpoint(broker, symbol, check_active):
    check_active()
    return close_selection(broker, broker.symbol_close_items(symbol), 100, check_active, order_mode="MID")


def reverse_position(broker, items, sizing, check_active):
    """Close the selected longs, then split one post-close cash budget across them."""
    if not items or any(item["quantity"] <= 0 for item in items):
        raise ValidationError("请选择买方期权持仓反手。")
    if len({item["conid"] for item in items}) != len(items):
        raise ValidationError("所选持仓中有重复合约。")
    # Validate the percentage and all sizing inputs before submitting the first close.
    size_order(cash=0, ask=1, multiplier=100, **sizing)
    targets = []
    for item in items:
        check_active()
        source = selected_close_preview(broker, item, 100)["contract"]
        if source.get("right") not in ("C", "P") or not source.get("trading_class"):
            raise ValidationError("无法核对原仓期权方向或交易类别。")
        band = broker.reverse_entry_band(source["conid"], item["quantity"])
        settings = dict(sizing, symbol=source["symbol"], expiry=source["expiry"],
                        trading_class=source["trading_class"], right="P" if source["right"] == "C" else "C",
                        open_action="BUY", order_mode="MKT", selection_mode="depth")
        if band:
            settings["moneyness"], settings["depth"] = band
        else:
            settings["mirror_source"] = {k: source[k] for k in ("symbol", "expiry", "trading_class", "right", "strike")}
        # Validate the series and order book. Re-select using a fresh spot after all closes.
        candidate = broker.preview(settings)
        broker.check_reverse_entry(candidate["contract"]["conid"])
        targets.append(settings)

    closed, entries = [], []
    try:
        for item in items:
            check_active()
            preview = selected_close_preview(broker, item, 100)
            check_active()
            order = broker.close_confirm(preview["token"])
            broker.wait_reverse_flat(item["conid"], order, check_active)
            closed.append(order)
        if len(items) > 1:
            check_active()
            broker.confirm_reverse_flat({item["conid"] for item in items})
    except Exception as exc:
        raise ValidationError(f"反手已确认平仓 {len(closed)}/{len(items)} 笔。反向开仓已停止，请核对平仓回报。{exc}") from exc

    try:
        check_active()
        cash = broker.reverse_refresh_cash()
        total = decimal_value(cash) * decimal_value(sizing["percent"]) / 100
        if total <= 0:
            raise ValidationError("当前可用资金不足。")
        allocation = total / len(targets)
        for index, settings in enumerate(targets):
            check_active()
            if index:
                broker.wait_reverse_entry(entries[-1], check_active)
            opened = broker.preview(dict(settings, budget_mode="amount", cash_amount=float(allocation)))
            if opened["quantity"] < 1:
                raise ValidationError("当前分配预算不足一张。")
            check_active()
            entry = broker.buy(opened["token"])
            if entry["status"].split()[0] in ("Inactive", "Cancelled", "ApiCancelled", "UNKNOWN"):
                raise ValidationError(str(entry["status"]))
            entries.append(entry)
    except Exception as exc:
        raise ValidationError(f"原仓已平。反向开仓已返回 {len(entries)}/{len(targets)} 笔，请核对订单状态。{exc}") from exc
    return dict(closes=closed, entries=entries, budget=float(total))
