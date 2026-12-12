"""Read-only statistics for locally synchronized IBKR executions."""
import json
import calendar
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, time
from decimal import Decimal as D
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from zoneinfo import ZoneInfo
from stats_views import ClosedOrder, OrderDetail, StatsView, metrics, performance_metrics, quick_range

ET = ZoneInfo("America/New_York")
CN = ZoneInfo("Asia/Shanghai")




def trading_dates(first, last, selected):
    if selected.strip():
        days=sorted({date.fromisoformat(s) for s in re.split(r"[,，、\s]+", selected.strip()) if s})
        if not days:
            raise ValueError("请填写至少一个日期，格式为 YYYY-MM-DD。")
        return days
    a = date.fromisoformat(first.strip())
    b = date.fromisoformat((last.strip() or first).strip())
    if not 0 <= (b - a).days <= 3660:
        raise ValueError("结束日应在开始日之后或同日，范围最多十年。")
    return [a + timedelta(days=i) for i in range((b-a).days + 1)]


def bounds(days):
    return (datetime.combine(days[0], time.min, ET),
            datetime.combine(days[-1]+timedelta(days=1), time.min, ET))


def read_db(path):
    db = sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True, timeout=4)
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    return db


def scopes(path, broker):
    if broker != "ib":
        raise ValueError("IBKR only")
    if not path.is_file():
        return []
    with closing(read_db(path)) as db:
        return [(a, m) for a, m in db.execute("SELECT account,mode FROM scopes ORDER BY mode='LIVE' DESC, account")]


def closing_side(action):
    return {"SELL": "做多", "BUY": "做空"}.get(action, "待确认")


def ib_contract_label(row):
    symbol = row.get("symbol") or ""
    local = row.get("local_symbol")
    if local and local != symbol:
        return local
    if row.get("sec_type") in ("OPT", "FOP"):
        right = {"C": "Call", "P": "Put"}.get(row.get("right"), row.get("right"))
        parts = (symbol, row.get("expiry"), row.get("strike"), right)
        if all(part not in (None, "") for part in parts):
            return " ".join(map(str, parts))
        if row.get("conid"):
            return f"{symbol} #{row['conid']}".strip()
    return local or symbol or str(row.get("conid") or "未知合约")


def ib_exits(db, scope, days, *, timeline=False, with_basis=False, with_details=False):
    from history_groups import closing_trades, order_rows
    selected = set(days) if days is not None else None
    # Resolve execution corrections before checking the timestamp or quantity.
    all_rows = db.execute("""SELECT stamp,payload FROM (
        SELECT stamp,payload,ROW_NUMBER() OVER(PARTITION BY family ORDER BY revision DESC,exec_id DESC) AS priority
        FROM executions WHERE account=? AND mode=?) WHERE priority=1 AND stamp<? ORDER BY stamp""",
                          (*scope, bounds(days)[1].timestamp() if days else float("inf")))
    observed, shown = [], []
    for stamp, raw in all_rows:
        row = json.loads(raw)
        if not row["quantity"]:
            continue
        observed.append(row)
        if selected is None or datetime.fromtimestamp(stamp, ET).date() in selected:
            shown.append(row)
    opening_times = {} if with_details else None
    matched = closing_trades(observed, shown, ET.key, opening_times=opening_times)
    results = []
    ambiguous = defaultdict(int)
    for order in order_rows(shown).values():
        for row in order["fills"]:
            marker = {s.strip() for s in re.split(r"[,;]",row.get("open_close") or "")}
            rec = matched.get(row["exec_id"], {})
            val = row.get("realized_pnl")
            ccy = row.get("pnl_currency") or row["currency"]
            when = datetime.fromisoformat(row["timestamp"]).astimezone(ET)
            if not rec and "C" not in marker and (val in (None,0) or "O" in marker):
                if "O" not in marker and val in (None,0):
                    ambiguous[when.date()] += 1
                continue
            if val is None and rec.get("net") is not None:
                val, ccy = rec["net"], row["currency"]
            key = order["key"]
            if row.get("perm_id") and str(row["perm_id"]).isdigit() and int(row["perm_id"])>0:
                key = (row.get("conid"), row.get("local_symbol"), row.get("action"), "perm",str(row["perm_id"]))
            if with_basis or with_details:
                premium = rec.get("premium") if ccy == row["currency"] else None
                val = ClosedOrder(D(str(val)) if val is not None else None,
                                  D(str(premium)) if premium and premium > 0 else None)
            if with_details:
                qty = D(str(row["quantity"]))
                closed = rec.get("quantity")
                if closed is not None:
                    closed = D(str(closed))
                # A mixed open/close fill may include an unallocated opening leg.
                if "C" in marker and "O" not in marker:
                    closed = qty
                elif closed == qty and rec.get("premium") is None:
                    closed = None
                val = OrderDetail(val, ib_contract_label(row), closing_side(row.get("action")), closed, 1,
                                  opening_times.get(row["exec_id"]))
            results.append((when if timeline else when.date(), ccy, key, val))
    return results, ambiguous if timeline else sum(ambiguous.values())


def grouped(exits):
    orders = defaultdict(list)
    latest = {}
    for when, currency, order, amount in exits:
        day = when.date() if isinstance(when, datetime) else when
        key = day, currency, order
        orders[key].append(amount)
        newer = key not in latest
        if not newer:
            previous = latest[key]
            # The fall DST transition repeats an hour of ET wall-clock times.
            newer = when.timestamp() > previous.timestamp() if isinstance(when, datetime) else when > previous
        if newer:
            latest[key] = when
    def summed(values):
        return None if None in values else sum(D(str(n)) for n in values)

    result = []
    for key, fills in orders.items():
        detailed = isinstance(fills[0], OrderDetail)
        outcomes = [fill.outcome for fill in fills] if detailed else fills
        if isinstance(outcomes[0], ClosedOrder):
            outcome = ClosedOrder(summed([f.pnl for f in outcomes]), summed([f.entry_value for f in outcomes]))
        else:
            outcome = summed(outcomes)
        if detailed:
            opening_times = [fill.opened_at for fill in fills]
            opened_at = (min(opening_times, key=datetime.timestamp)
                         if all(stamp is not None for stamp in opening_times) else None)
            outcome = OrderDetail(outcome, fills[0].symbol, fills[0].side,
                                  summed([f.quantity for f in fills]), sum(f.fill_count for f in fills), opened_at)
        result.append((latest[key], key[1], outcome))
    return result


def calendar_picker(parent, initial, apply, *, separate=False):
    picker = tk.Toplevel(parent)
    picker.title("选择美东交易日")
    picker.transient(parent)
    frame = ttk.Frame(picker, padding=14)
    frame.pack()
    mode = tk.StringVar(picker, "多日" if separate else "区间")
    choices = set(initial)
    start = min(choices, default=None)
    end = max(choices, default=None)
    waiting = False
    month = (start or datetime.now(ET).date()).replace(day=1)
    modes = ttk.Frame(frame)
    modes.pack(fill="x", pady=(0, 8))
    caption = tk.StringVar(picker)
    status = tk.StringVar(picker)

    def reset():
        nonlocal start, end, waiting
        start = end = None
        waiting = False
        choices.clear()
        draw()

    for label, value in (("连续区间", "区间"), ("不连续日期", "多日")):
        ttk.Radiobutton(modes, text=label, value=value, variable=mode,
                        command=reset).pack(side="left", padx=(0, 12))
    header = ttk.Frame(frame)
    header.pack(fill="x")
    def move(delta):
        nonlocal month
        index = month.year * 12 + month.month - 1 + delta
        if 1 <= index // 12 <= 9999:
            month = date(index // 12, index % 12 + 1, 1)
            draw()
    ttk.Button(header, text="‹", width=4, command=lambda: move(-1)).pack(side="left")
    ttk.Label(header, textvariable=caption, anchor="center").pack(side="left", expand=True)
    ttk.Button(header, text="›", width=4, command=lambda: move(1)).pack(side="right")
    grid = ttk.Frame(frame)
    grid.pack(pady=8)
    width, height = 38, 29
    for col, label in enumerate("一二三四五六日"):
        ttk.Label(grid, text=label, anchor="center").grid(row=0, column=col)
        grid.columnconfigure(col, minsize=width)
    canvas = tk.Canvas(grid, width=width*7, height=height*6, highlightthickness=0, background="#fafafa")
    canvas.grid(row=1, columnspan=7)
    cells = []
    visible = []
    for i in range(42):
        x, y = i % 7 * width, i // 7 * height
        box = canvas.create_rectangle(x+1,y+1,x+width-1,y+height-1, outline="")
        label = canvas.create_text(x+width/2,y+height/2, font=("Segoe UI", 10))
        cells.append((box, label))

    def draw():
        caption.set(f"{month.year} 年 {month.month} 月")
        offset, count = calendar.monthrange(month.year, month.month)
        visible.clear()
        for i, (box, label) in enumerate(cells):
            n = i - offset + 1
            day = month.replace(day=n) if 1 <= n <= count else None
            visible.append(day)
            selected = day and (day in choices if mode.get()=="多日" else start and start <= day <= end)
            endpoint = selected and (mode.get()=="多日" or day in (start,end))
            canvas.itemconfigure(box, fill="#17685c" if endpoint else "#cdebe2" if selected else "#fafafa")
            canvas.itemconfigure(label, text=str(n) if day else "", fill="#ffffff" if endpoint else "#263c3b")
        if mode.get()=="多日":
            status.set(f"已选 {len(choices)} 天 · 再点可取消")
        elif waiting:
            status.set(f"开始 {start:%m/%d} · 请选择结束日，可跨月")
        elif start:
            status.set(f"{start:%Y/%m/%d} — {end:%Y/%m/%d} · 点击可重选")
        else:
            status.set("先点开始日，再点结束日")

    def select(event):
        nonlocal start, end, waiting
        if not (0 <= event.x < width*7 and 0 <= event.y < height*6):
            return
        day = visible[event.y//height*7 + event.x//width]
        if not day:
            return
        if mode.get()=="多日":
            choices.symmetric_difference_update((day,))
        elif waiting:
            start, end = sorted((start, day))
            waiting = False
        else:
            start = end = day
            waiting = True
        draw()
    canvas.bind("<Button-1>", select)
    def done():
        if mode.get()=="多日" and choices:
            apply(sorted(choices), True)
        elif mode.get()=="区间" and start:
            if (end-start).days > 3660:
                status.set("日期范围最多十年，请重新选择")
                return
            apply([start, end], False)
        else:
            return
        picker.destroy()
    ttk.Label(frame, textvariable=status).pack(anchor="w")
    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(6,0))
    ttk.Button(buttons, text="清空", command=reset).pack(side="left")
    ttk.Button(buttons, text="应用所选日期", command=done).pack(side="right")
    picker.bind("<Escape>", lambda _: picker.destroy())
    draw()
    return picker


def open_stats(parent, broker, path, preferred=None, sync_dates=None, *, initial_tab="calendar"):
    import queue
    import threading
    window = tk.Toplevel(parent)
    window.title("IBKR · 美东交易日统计")
    window.geometry(f"{min(1050, window.winfo_screenwidth()-40)}x{min(790, window.winfo_screenheight()-95)}")
    root = ttk.Frame(window,padding=(14,8))
    root.pack(fill="both",expand=True)
    ttk.Label(root,text="美东交易日统计",font=("Microsoft YaHei UI",17,"bold")).pack(anchor="w")
    accounts = ttk.Frame(root); accounts.pack(fill="x")
    ttk.Label(accounts,text="账户").pack(side="left")
    acct = tk.StringVar()
    chooser = ttk.Combobox(accounts,textvariable=acct,state="readonly",width=48); chooser.pack(side="left",padx=8)
    info = tk.StringVar()
    ttk.Label(root,textvariable=info).pack(anchor="w",pady=(5,0))
    form=ttk.Frame(root); form.pack(fill="x",pady=5)
    day = str(datetime.now(ET).date())
    start, end, picked = tk.StringVar(value=day),tk.StringVar(value=day),tk.StringVar()
    for label,var,width in [("开始",start,11),("结束",end,11),("指定多日（逗号分隔）",picked,21)]:
        ttk.Label(form,text=label).pack(side="left")
        ttk.Entry(form,textvariable=var,width=width).pack(side="left",padx=(3,10))
    msg=tk.StringVar()
    period = "一天"
    def apply_period(value):
        nonlocal period
        period = value
        refresh(focus_month=True)

    def apply_day(value):
        set_custom([value], False)

    view = StatsView(root, datetime.now(ET).date(), apply_day, apply_period,
                     path.parent / "stats_display.json", initial_tab)
    view.pack(fill="both", expand=True, pady=(0, 4))
    ttk.Label(root,textvariable=msg,wraplength=940).pack(anchor="w")
    ttk.Label(root,text="仓位收益率＝每笔平仓盈亏 ÷ 对应开仓价值（期权用权利金）。分别平均盈利单和亏损单的收益率，再取两者比值的绝对值。括号内为可计算单数/总单数。",wraplength=940).pack(anchor="w",pady=(5,0))
    generation=0
    record_key = None
    uncertain = {}
    earliest = None
    lookup={}
    def populate():
        nonlocal lookup
        choices=scopes(path,broker)
        if preferred and preferred not in choices:
            choices.insert(0,preferred)
        lookup={}
        for key in choices:
            a,m=key
            label=f"{m}  ·  {a}"
            lookup[label]=key
        chooser["values"]=list(lookup)
        current=next((k for k,v in lookup.items() if v==preferred),None)
        if acct.get() not in lookup:
            acct.set(current or next(iter(lookup),""))
    def render_period(focus_month):
        if period == "自选":
            days = trading_dates(start.get(), end.get(), picked.get())
        else:
            first, last = quick_range(period, datetime.now(ET).date(), earliest)
            days = [first + timedelta(days=i) for i in range((last-first).days+1)]
            start.set(str(first)); end.set(str(last)); picked.set("")
        view.select_days(days, period, focus_month)
        if view.pending:
            return
        a, b = bounds(days)
        text = f"{days[0]} 至 {days[-1]} · {len(days)} 个美东日期。北京时间 {a.astimezone(CN):%m-%d %H:%M} 至 {b.astimezone(CN):%m-%d %H:%M}（不含终点）。"
        unknown = sum(uncertain.get(d, 0) for d in days)
        if unknown:
            text += f" 有 {unknown} 条成交未标明开平，未计入。"
        msg.set(text)

    def refresh(*_, focus_month=False):
        nonlocal generation, record_key, earliest, uncertain
        try:
            populate()
            scope=lookup.get(acct.get())
            info.set("券商已实现 / 已知费后盈亏")
            key = (scope, fingerprint())
            if key == record_key:
                render_period(focus_month)
                return
            generation += 1
            token = generation
            record_key = key
            earliest, uncertain = None, {}
            if not scope or not scope[0] or not path.is_file():
                view.set_records([])
                render_period(focus_month)
                msg.set("没有已同步成交。可先同步所选日期或导入券商报表。")
                return
            view.set_records([], "读取中")
            render_period(focus_month)
        except (ValueError,sqlite3.Error,OSError) as exc:
            generation += 1
            record_key = None
            view.set_records([], "请检查输入")
            view.render()
            msg.set("请检查日期或记录库："+str(exc)); return
        msg.set("正在读取成交…")
        jobs=queue.Queue()
        def read():
            try:
                with closing(read_db(path)) as db:
                    trades,ambiguous=ib_exits(db,scope,None,timeline=True,with_details=True)
                jobs.put((grouped(trades),ambiguous,None))
            except Exception as exc:
                jobs.put(([],{},str(exc)))
        def poll():
            nonlocal earliest, uncertain, record_key
            if not window.winfo_exists() or token!=generation: return
            try: rows, ambiguous, error=jobs.get_nowait()
            except queue.Empty:
                window.after(60,poll); return
            if error:
                record_key = None
                view.set_records([], "读取失败")
                view.render()
                msg.set("读取失败："+error)
                return
            uncertain = ambiguous
            earliest = min([t.date() for t, _, _ in rows] + list(uncertain), default=None)
            view.set_records(rows)
            try:
                render_period(False)
            except ValueError as exc:
                msg.set("请检查日期："+str(exc))
        threading.Thread(target=read,daemon=True).start()
        window.after(25,poll)
    def set_custom(days, separate):
        start.set(str(days[0])); end.set(str(days[-1]))
        picked.set(", ".join(map(str, days)) if separate else "")
        apply_period("自选")

    def choose_dates():
        try: initial=trading_dates(start.get(),end.get(),picked.get())
        except ValueError: initial=[]
        calendar_picker(window,initial,set_custom,separate=bool(picked.get().strip()))
    ttk.Button(form,text="选日期…",command=choose_dates).pack(side="left",padx=3)
    ttk.Button(form,text="计算",command=lambda: apply_period("自选")).pack(side="left")
    if sync_dates:
        def sync():
            try:
                days=trading_dates(start.get(),end.get(),picked.get())
                msg.set(sync_dates(lookup.get(acct.get()),str(days[0]),str(days[-1])))
            except (ValueError,RuntimeError) as exc:
                msg.set(str(exc))
        ttk.Button(accounts,text="同步所选日期的成交",command=sync).pack(side="right")
    def fingerprint():
        signature=[]
        for filename in (path,Path(str(path)+"-wal")):
            try:
                st=filename.stat()
                signature.append((st.st_mtime_ns,st.st_size))
            except OSError:
                signature.append(None)
        return signature
    last_change=fingerprint()
    def follow_updates():
        nonlocal last_change
        now=fingerprint()
        today = datetime.now(ET).date()
        rollover = period != "自选" and view.days[-1] != today
        if now!=last_change or rollover:
            last_change=now
            follow_month = rollover and view.month == view.days[-1].replace(day=1)
            refresh(focus_month=follow_month)
        window.after(2500,follow_updates)
    chooser.bind("<<ComboboxSelected>>",refresh)
    for field in form.winfo_children():
        if isinstance(field, ttk.Entry):
            field.bind("<Return>", lambda _: apply_period("自选"))
    refresh()
    window.after(2500,follow_updates)
    return window


if __name__=="__main__":
    import ctypes
    base=Path(__file__).resolve().parent
    kind="ib"
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p("Vincent.TradeDesk."+kind+"stats"))
    root=tk.Tk(); root.withdraw()
    icon=base/"assets"/(kind+"stats.ico")
    root.iconbitmap(default=str(icon))
    path=base/"data"/"trade_history.sqlite3"
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--view", choices=("calendar", "chart", "table"), default="calendar")
    top=open_stats(root,kind,path,initial_tab=parser.parse_args().view)
    top.protocol("WM_DELETE_WINDOW",root.destroy)
    root.mainloop()
