"""Calendar and period views for the local execution statistics window."""
import calendar
import json
import os
import tkinter as tk
from bisect import bisect_left
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from itertools import groupby
from tempfile import NamedTemporaryFile
from tkinter import font as tkfont, ttk
from typing import NamedTuple
from zoneinfo import ZoneInfo


PERIODS = ("一天", "一周", "一个月", "一年", "全部")
TABS = {"calendar": "交易日历", "chart": "表现曲线", "table": "每日明细", "orders": "当日逐单明细"}
ET = ZoneInfo("America/New_York")
BEIJING = ZoneInfo("Asia/Shanghai")
CASH, RATE = "累计已知盈亏", "累计胜率"
BY_RETURN, BY_AMOUNT = "按仓位收益率", "按实际金额"
ALL_CURRENCIES = "全部币种"
INK, MUTED, BLUE = "#20334b", "#54677c", "#245ba1"
LONG_COLOR, SHORT_COLOR = "#1759a6", "#74419a"
PROFIT_COLOR, LOSS_COLOR = "#167044", "#b02e38"


def pnl_color(amount):
    if amount is None or amount == 0:
        return MUTED
    return PROFIT_COLOR if amount > 0 else LOSS_COLOR


class ClosedOrder(NamedTuple):
    pnl: Decimal | None
    entry_value: Decimal | None

    def position_return(self):
        if self.pnl == 0:
            return Decimal(0)
        if self.pnl is not None and self.entry_value is not None and self.entry_value > 0:
            return self.pnl / self.entry_value
        return None


class OrderDetail(NamedTuple):
    outcome: ClosedOrder
    symbol: str
    side: str
    quantity: Decimal | None
    fill_count: int
    opened_at: datetime | None = None


class OrderCellColors:
    """Paint individual cells on Tk 8.6, whose Treeview tags apply to entire rows."""

    def __init__(self, table, font, scrollbar):
        self.table = table
        self.font = font
        self.by_row = {}
        self.labels = []
        self.pending = None
        style = ttk.Style(table)
        name = table.cget("style")
        self.background = style.lookup(name, "background") or "white"
        self.selected = "#D9E9FA"
        style.map(name, background=[("selected", self.selected)], foreground=[("selected", INK)])

        def scrolled(first, last):
            scrollbar.set(first, last)
            self.refresh()

        table.configure(yscrollcommand=scrolled)
        for event in ("<Configure>", "<Map>", "<<TreeviewSelect>>", "<B1-Motion>", "<ButtonRelease-1>"):
            table.bind(event, self.refresh, add="+")
        table.bind("<Destroy>", self.cancel, add="+")

    def clear(self):
        self.by_row.clear()
        for label in self.labels:
            label.place_forget()

    def refresh(self, _event=None):
        if self.pending is None:
            self.pending = self.table.after_idle(self.paint)

    def cancel(self, _event):
        if self.pending is not None:
            self.table.after_cancel(self.pending)
            self.pending = None

    def new_label(self):
        label = tk.Label(self.table, font=self.font, bd=0, highlightthickness=0, padx=0, pady=0,
                         takefocus=False)
        # Forward native Treeview interactions, including modifier-click and wheel scrolling.
        def relay(event, sequence):
            options = dict(x=event.x_root - self.table.winfo_rootx(),
                           y=event.y_root - self.table.winfo_rooty(), state=event.state)
            if sequence == "<MouseWheel>":
                options["delta"] = event.delta
            self.table.event_generate(sequence, **options)
            return "break"

        for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>", "<B1-Motion>", "<MouseWheel>"):
            label.bind(sequence, lambda event, s=sequence: relay(event, s))
        self.labels.append(label)
        return label

    def paint(self):
        self.pending = None
        table = self.table
        rows = table.get_children()
        first, last = table.yview()
        selected = set(table.selection())
        used = 0
        for iid in rows[max(0, int(first * len(rows)) - 1):int(last * len(rows)) + 2]:
            for column, color in self.by_row.get(iid, {}).items():
                box = table.bbox(iid, column)
                if not box:
                    continue
                x, y, width, height = box
                label = self.labels[used] if used < len(self.labels) else self.new_label()
                label.configure(text=table.set(iid, column), fg=color,
                                bg=self.selected if iid in selected else self.background)
                label.place(x=x, y=y, width=width, height=height)
                used += 1
        for label in self.labels[used:]:
            label.place_forget()


def clock_text(stamp):
    clock = stamp.strftime("%H:%M:%S")
    if stamp.microsecond:
        clock += f".{stamp.microsecond:06d}".rstrip("0")
    return clock


def holding_time(opened, closed):
    elapsed = closed.astimezone(timezone.utc) - opened.astimezone(timezone.utc)
    if elapsed < timedelta(seconds=1) and elapsed.microseconds:
        return f"{elapsed.microseconds / 1000:g} 毫秒"
    hours, rem = divmod(elapsed.seconds, 3600)
    mins, secs = divmod(rem, 60)
    return (f"{elapsed.days}天 " if elapsed.days else "") + f"{hours}:{mins:02d}:{secs:02d}"


def shift_month(day, delta):
    year, month = divmod(day.year * 12 + day.month - 1 + delta, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def quick_range(period, today, earliest=None):
    if period == "一天":
        start = today
    elif period == "一周":
        start = today - timedelta(days=6)
    elif period in ("一个月", "一年"):
        start = shift_month(today, -1 if period == "一个月" else -12) + timedelta(days=1)
    elif period == "全部":
        start = min(earliest or today, today)
    else:
        raise ValueError("未知周期")
    return start, today


def metrics(amounts):
    wins = [x for x in amounts if x is not None and x > 0]
    losses = [x for x in amounts if x is not None and x < 0]
    flats = amounts.count(0)
    n = len(wins) + len(losses) + flats
    missing = len(amounts) - n
    if wins and losses:
        avg_win = sum(wins) / len(wins)
        avg_loss = abs(sum(losses) / len(losses))
        ratio = f"{avg_win / avg_loss:.2f} : 1"
    elif missing:
        ratio = "盈亏待确认"
    elif wins:
        ratio = "无亏损单"
    elif losses:
        ratio = "无盈利单"
    elif flats:
        ratio = "全部持平"
    else:
        ratio = "无记录"
    return (n, len(wins), len(losses), flats, missing,
            f"{len(wins)/n:.1%}" if n else "—",
            ratio,
            f"{sum(wins)+sum(losses):+,.2f}" if n else "—")


def performance_metrics(orders, mode=BY_RETURN, *, mixed=False):
    amounts = [order.pnl for order in orders]
    if mixed:
        # Only the sign and the dimensionless position return can be pooled across currencies.
        cash = (*metrics([None if n is None else (n>0)-(n<0) for n in amounts])[:6],
                "分币种查看", "分币种查看")
    else:
        cash = metrics(amounts)
    if mode == BY_AMOUNT or not orders:
        return cash
    # A known flat has zero return regardless of size. It never enters either mean.
    returns = metrics([order.position_return() for order in orders])
    ratio = returns[6]
    if returns[4]:
        if not (returns[1] and returns[2]):
            if not cash[4] and not (cash[1] and cash[2]):
                ratio = ("无亏损单" if cash[1] else "无盈利单" if cash[2] else "全部持平")
            else:
                ratio = "待确认"
        ratio += f"（{returns[0]}/{len(orders)}单）"
    return (*cash[:6], ratio, cash[7])


def curve_points(rows, intraday, metric):
    """A single day has one step per completed order, longer periods one per active date."""
    valid = [(stamp, amount) for stamp, amount in rows if amount is not None]
    if intraday:
        groups = ((row[0], (row,)) for row in valid)
    else:
        groups = groupby(valid, key=lambda row: row[0].date())
    count = wins = 0
    total = Decimal(0)
    points = []
    for stamp, group in groups:
        for _, amount in group:
            count += 1
            wins += amount > 0
            total += amount
        points.append((stamp, (100 * wins / count) if metric == RATE else total))
    return points


def read_privacy(path):
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("hide_amounts") is not False
    except (OSError, ValueError, AttributeError):
        return True


def save_privacy(path, hidden):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as tmp:
        json.dump({"hide_amounts": hidden}, tmp)
    try:
        os.replace(tmp.name, path)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)


class StatsView(ttk.Frame):
    def __init__(self, parent, today, on_day, on_period, privacy_file, initial_tab):
        super().__init__(parent)
        self.on_day = on_day
        self.privacy_file = privacy_file
        self.month = today.replace(day=1)
        self.days = [today]
        self.period = tk.StringVar(self)
        self.ratio_mode = tk.StringVar(self, value=BY_RETURN)
        self.currency = tk.StringVar(self)
        self.hidden = tk.BooleanVar(self, value=read_privacy(privacy_file))
        self.metric = tk.StringVar(self, value=RATE if self.hidden.get() else CASH)
        self.cash_metric = CASH
        self.data = {}
        self.daily = {}
        self.order_details = {}
        self.points = []
        self.pending = ""

        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(4, 6))
        ttk.Label(toolbar, text="统计周期").pack(side="left", padx=(0, 8))
        for label in PERIODS:
            ttk.Radiobutton(toolbar, text=label, value=label, variable=self.period,
                            command=lambda p=label: on_period(p)).pack(side="left", padx=(0, 7))
        ttk.Label(toolbar, text="盈亏比").pack(side="left", padx=(8, 4))
        ratio_box = ttk.Combobox(toolbar, values=(BY_RETURN, BY_AMOUNT), state="readonly",
                                 width=12, textvariable=self.ratio_mode)
        ratio_box.pack(side="left")
        ratio_box.bind("<<ComboboxSelected>>", lambda _: self.render())
        ttk.Checkbutton(toolbar, text="隐藏盈亏金额", variable=self.hidden,
                        command=self.toggle_privacy).pack(side="right")
        self.ccy_box = ttk.Combobox(toolbar, width=7, state="readonly", textvariable=self.currency)
        self.ccy_box.pack(side="right", padx=(5, 15))
        self.ccy_box.bind("<<ComboboxSelected>>", lambda _: self.render())
        ttk.Label(toolbar, text="币种").pack(side="right")

        summary = tk.Frame(self, bg="#eaf0f7", padx=10, pady=5)
        summary.pack(fill="x", pady=(0, 6))
        self.summary_values = []
        for i, label in enumerate(("周期胜率", "平均盈亏比", "有效平仓单", "已知盈亏")):
            summary.columnconfigure(i, weight=1, uniform="stat")
            heading = tk.Label(summary, text=label, bg="#eaf0f7", fg=MUTED, anchor="w")
            heading.grid(row=0, column=i, sticky="ew", padx=6)
            if i == 1:
                self.ratio_heading = heading
            value = tk.Label(summary, bg="#eaf0f7", fg=INK, anchor="w", font=("Segoe UI", 14, "bold"))
            value.grid(row=1, column=i, sticky="ew", padx=6)
            self.summary_values.append(value)

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True)
        self.pages = {}
        for key, label in TABS.items():
            frame = ttk.Frame(self.tabs, padding=(6, 4))
            self.tabs.add(frame, text=label)
            self.pages[key] = frame
        self.build_calendar()
        self.build_chart()
        self.build_table()
        self.build_order_details()
        self.tabs.select(self.pages[initial_tab])
        self.tabs.bind("<<NotebookTabChanged>>", lambda _: self.draw_chart())

    def build_calendar(self):
        page = self.pages["calendar"]
        header = ttk.Frame(page)
        header.pack(fill="x")
        ttk.Button(header, text="‹ 上月", command=lambda: self.move_month(-1)).pack(side="left")
        self.month_title = ttk.Label(header, anchor="center", width=15, font=("Microsoft YaHei UI", 11, "bold"))
        self.month_title.pack(side="left")
        ttk.Button(header, text="下月 ›", command=lambda: self.move_month(1)).pack(side="left")
        ttk.Label(header, text="点日期查看当天的平仓单", foreground=MUTED).pack(side="right", padx=4)
        weekdays = ttk.Frame(page)
        weekdays.pack(fill="x")
        for col, name in enumerate("一二三四五六日"):
            weekdays.columnconfigure(col, weight=1, uniform="week")
            ttk.Label(weekdays, text="周" + name, anchor="center", foreground=MUTED).grid(row=0, column=col, sticky="ew")
        # Keep all six weeks usable on small screens or at high display scaling.
        self.cal_canvas = tk.Canvas(page, height=290, highlightthickness=0, bg="white")
        scrollbar = ttk.Scrollbar(page, command=self.cal_canvas.yview)
        scrollbar.pack(side="right", fill="y")
        self.cal_canvas.configure(yscrollcommand=scrollbar.set)
        self.cal_canvas.pack(fill="both", expand=True)
        self.grid_frame = tk.Frame(self.cal_canvas, bg="#d9e2ec")
        self.cal_item = self.cal_canvas.create_window(0, 0, anchor="nw", window=self.grid_frame)
        self.cal_canvas.bind("<Configure>", lambda _: self.size_calendar())
        self.grid_frame.bind("<Configure>", lambda _: self.cal_canvas.configure(scrollregion=self.cal_canvas.bbox("all")))
        for col in range(7):
            self.grid_frame.columnconfigure(col, weight=1, uniform="day")

    def size_calendar(self):
        height = max(self.cal_canvas.winfo_height(), self.grid_frame.winfo_reqheight())
        self.cal_canvas.itemconfigure(self.cal_item, width=self.cal_canvas.winfo_width(), height=height)
        self.cal_canvas.configure(scrollregion=self.cal_canvas.bbox("all"))

    def move_month(self, delta):
        if 1 <= self.month.year + (self.month.month - 1 + delta) // 12 <= 9999:
            self.month = shift_month(self.month, delta)
            self.draw_calendar()

    def draw_calendar(self):
        self.month_title.config(text=f"{self.month.year} 年 {self.month.month} 月")
        for child in self.grid_frame.winfo_children():
            child.destroy()
        month_rows = calendar.monthcalendar(self.month.year, self.month.month)
        selected = set(self.days)
        daily = self.daily.get(self.currency.get(), {})
        for r in range(6):
            self.grid_frame.rowconfigure(r, weight=int(r < len(month_rows)), uniform="week" if r < len(month_rows) else "")
        for r, week in enumerate(month_rows):
            for c, number in enumerate(week):
                if not number:
                    tk.Frame(self.grid_frame, bg="#f3f6f9").grid(row=r, column=c, sticky="nsew", padx=1, pady=1)
                    continue
                day = self.month.replace(day=number)
                label = f"{number:02d}"
                values = daily.get(day)
                if self.pending:
                    label += "\n" + self.pending
                elif values:
                    *_, rate, ratio, net = performance_metrics(values, self.ratio_mode.get(), mixed=self.currency.get()==ALL_CURRENCIES)
                    label += f"\n胜率 {rate}\n盈亏比 {ratio}"
                    if not self.hidden.get():
                        label += f"\n盈亏 {net}"
                else:
                    label += "\n无记录"
                bg = "#e1edfc" if day in selected else ("#ffffff" if values else "#f7f9fc")
                cell = tk.Button(self.grid_frame, text=label, anchor="nw", justify="left",
                                 font=("Microsoft YaHei UI", 9), padx=6, pady=2, bd=0,
                                 bg=bg, fg=INK if values else MUTED, activebackground="#d4e4f6",
                                 command=lambda d=day: self.open_order_day(d))
                cell.grid(row=r, column=c, sticky="nsew", padx=1, pady=1)
                cell.bind("<MouseWheel>", lambda e: self.cal_canvas.yview_scroll(-int(e.delta / 120), "units"))
        self.cal_canvas.after_idle(self.size_calendar)

    def build_table(self):
        page = self.pages["table"]
        columns = ("美东日期", "有效单", "盈利", "亏损", "持平", "缺值", "胜率", "平均盈亏比", "已知盈亏")
        self.table = ttk.Treeview(page, columns=columns, show="headings", height=7)
        for col, width in zip(columns, (115, 65, 60, 60, 60, 60, 75, 160, 110)):
            self.table.heading(col, text=col)
            self.table.column(col, width=width, minwidth=45, anchor="center")
        scroll = ttk.Scrollbar(page, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)

    def open_order_day(self, day):
        self.on_day(day)
        if self.days == [day]:
            self.tabs.select(self.pages["orders"])

    def build_order_details(self):
        page = self.pages["orders"]
        header = ttk.Frame(page)
        header.pack(fill="x", pady=(2, 4))
        self.order_back = ttk.Button(header, text="‹ 返回日历",
                                     command=lambda: self.tabs.select(self.pages["calendar"]))
        self.order_back.pack(side="left")
        self.order_day_title = tk.StringVar(self)
        ttk.Label(header, textvariable=self.order_day_title,
                  font=("Microsoft YaHei UI", 11, "bold")).pack(side="left", padx=10)
        count_bar = ttk.Frame(page)
        count_bar.pack(anchor="w", pady=(0, 6))
        self.order_count_labels = []
        for color in (MUTED, PROFIT_COLOR, LOSS_COLOR, MUTED, MUTED):
            label = ttk.Label(count_bar, foreground=color)
            label.pack(side="left", padx=(0, 8))
            self.order_count_labels.append(label)

        body = ttk.Frame(page)
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        fields = (("symbol", "合约", "SOXLUSDT"), ("side", "方向", "做空"),
                  ("open_time", "开仓·美东", "12-31 09:46:08"),
                  ("time", "平仓·美东", "09:46:08.083 EST"),
                  ("beijing_time", "平仓·北京", "22:46:08 次日"),
                  ("duration", "持仓时长", "12天 0:00:00"),
                  ("quantity", "平仓量", "9999.999"), ("fills", "成交笔数", "100"),
                  ("result", "结果", "待确认"), ("return", "仓位收益率", "+100.00%"),
                  ("pnl", "已实现盈亏", "-10,000.00"), ("currency", "币种", "USDT"))
        # Each open statistics window can have a different width.
        style_key = f"Orders{id(self)}.Treeview"
        self.order_table = ttk.Treeview(body, columns=[key for key, _, _ in fields],
                                        style=style_key, show="headings", height=7)
        style = ttk.Style(self)
        self.order_font = tkfont.Font(root=self, font=style.lookup("Treeview", "font") or "TkDefaultFont")
        self.order_heading_font = tkfont.Font(root=self, font=style.lookup("Treeview.Heading", "font") or "TkHeadingFont")
        size = self.order_font.cget("size")
        self.order_font_px = round(size * self.winfo_fpixels("1p")) if size > 0 else abs(size)
        style.configure(style_key, font=self.order_font)
        style.configure(style_key + ".Heading", font=self.order_heading_font)
        self.order_default_samples = {key: sample for key, _, sample in fields}
        self.order_samples = self.order_default_samples.copy()
        for key, title, _ in fields:
            self.order_table.heading(key, text=title)
            self.order_table.column(key, width=70, minwidth=22, stretch=False,
                                    anchor="w" if key == "symbol" else "center")
        vertical = ttk.Scrollbar(body, orient="vertical", command=self.order_table.yview)
        self.order_table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        self.order_inspection = tk.StringVar(self)
        caption = ttk.Label(page, textvariable=self.order_inspection, foreground=MUTED)
        caption.pack(fill="x", pady=(4, 0))
        caption.bind("<Configure>", lambda e: caption.configure(wraplength=max(1,e.width-8)))
        self.order_table.bind("<<TreeviewSelect>>", self.inspect_order)
        self.order_table.bind("<Configure>", lambda e: self.fit_order_columns(e.width))
        self.order_colors = OrderCellColors(self.order_table, self.order_font, vertical)
        self.order_stamps = {}

    def fit_order_columns(self, width):
        if width < 100:
            return
        available = width - 4
        keys = self.order_table["columns"]
        for pixels in range(self.order_font_px, min(10, self.order_font_px) - 1, -1):
            self.order_font.configure(size=-pixels)
            self.order_heading_font.configure(size=-pixels)
            sizes = [max(self.order_font.measure(self.order_samples[key]),
                         self.order_heading_font.measure(self.order_table.heading(key, "text"))) + 8
                     for key in keys]
            if sum(sizes) <= available:
                break
        delta = available - sum(sizes)
        if delta < 0:
            ideal = sum(sizes)
            sizes = [max(22, int(w * available / ideal)) for w in sizes]
        else:
            # Wider windows give the clocks and numeric columns breathing room.
            # The contract column stays close to the width of its identifiers.
            extra, rest = divmod(delta, len(keys) - 1)
            for i in range(1, len(keys)):
                sizes[i] += extra + (i <= rest)
        for key, size in zip(keys, sizes):
            self.order_table.column(key, width=size)
        self.order_colors.refresh()

    def inspect_order(self, _event=None):
        selected = self.order_table.selection()
        if not selected or selected[0] not in self.order_stamps:
            self.order_inspection.set("")
            return
        symbol, opened, closed = self.order_stamps[selected[0]]
        def exact(stamp):
            if stamp is None:
                return "待确认"
            bj = stamp.astimezone(BEIJING)
            return (f"{stamp:%Y-%m-%d} {clock_text(stamp)} {stamp.tzname()} / "
                    f"{bj:%Y-%m-%d} {clock_text(bj)} 北京")
        self.order_inspection.set(f"{symbol}　开仓 {exact(opened)}　平仓 {exact(closed)}")

    def show_order_counts(self, *parts):
        for index, label in enumerate(self.order_count_labels):
            label.configure(text=parts[index] if index < len(parts) else "")

    def render_order_details(self, counts):
        page = self.pages["orders"]
        self.order_colors.clear()
        self.order_stamps.clear()
        self.order_inspection.set("")
        self.order_table.delete(*self.order_table.get_children())
        if len(self.days) != 1:
            if self.tabs.select() == str(page):
                self.tabs.select(self.pages["calendar"])
            self.tabs.tab(page, state="disabled")
            self.order_day_title.set("")
            self.show_order_counts()
            return
        self.tabs.tab(page, state="normal")
        day = self.days[0]
        self.order_day_title.set(f"{day:%Y-%m-%d}（美东）")
        count, wins, losses, flats, unknown = counts[:5]
        if self.pending or not (count or unknown):
            self.show_order_counts(self.pending or "当天没有已同步的平仓单")
            return
        self.show_order_counts(f"共 {count + unknown} 单平仓", f"盈利 {wins} 单",
                               f"亏损 {losses} 单", f"持平 {flats} 单",
                               f"盈亏待确认 {unknown} 单" if unknown else "")
        currency = self.currency.get()
        hidden = self.hidden.get()
        samples = {key: {sample} for key, sample in self.order_default_samples.items()}
        samples["symbol"].clear()
        for stamp, ccy, detail in self.order_details.get(day, ()):
            if currency != ALL_CURRENCIES and ccy != currency:
                continue
            pnl = detail.outcome.pnl
            result = "待确认" if pnl is None else "盈利" if pnl > 0 else "亏损" if pnl < 0 else "持平"
            rate = detail.outcome.position_return()
            bj = stamp.astimezone(BEIJING)
            bj_clock = bj.strftime("%H:%M:%S") + (" 次日" if bj.date() > day else "")
            opened = detail.opened_at
            if opened is not None and opened.tzinfo is not None and opened.timestamp() <= stamp.timestamp():
                opened = opened.astimezone(ET)
                open_clock = opened.strftime("%H:%M:%S" if opened.date() == day else "%m-%d %H:%M:%S")
                # The ET clock repeats one hour on the fall transition.
                if opened.replace(fold=0).utcoffset() != opened.replace(fold=1).utcoffset():
                    open_clock += " " + opened.tzname()
                duration = holding_time(opened, stamp)
            else:
                opened = None
                open_clock = duration = "待确认"
            symbol = detail.symbol or "—"
            values = (
                symbol, detail.side or "—", open_clock, f"{clock_text(stamp)} {stamp.tzname()}", bj_clock, duration,
                format(detail.quantity.normalize(), "f") if detail.quantity is not None else "—",
                detail.fill_count or "—", result, f"{rate:+.2%}" if rate is not None else "—",
                "已隐藏" if hidden else "待确认" if pnl is None else f"{pnl:+,.2f}", ccy)
            iid = self.order_table.insert("", "end", values=values)
            self.order_colors.by_row[iid] = {
                "side": {"做多": LONG_COLOR, "做空": SHORT_COLOR}.get(detail.side, MUTED),
                "result": pnl_color(pnl), "return": pnl_color(rate),
                "pnl": MUTED if hidden else pnl_color(pnl),
            }
            self.order_stamps[iid] = (symbol, opened, stamp)
            for choices, value in zip(samples.values(), values):
                choices.add(str(value))
        for key, choices in samples.items():
            self.order_samples[key] = max(choices, key=self.order_font.measure, default="合约")
        cap = "SPXW  261210C07200000"
        self.order_samples["symbol"] = min((self.order_samples["symbol"], cap), key=self.order_font.measure)
        self.fit_order_columns(self.order_table.winfo_width())

    def build_chart(self):
        page = self.pages["chart"]
        header = ttk.Frame(page)
        header.pack(fill="x")
        self.metric_box = ttk.Combobox(header, state="readonly", width=16, textvariable=self.metric)
        self.metric_box.pack(side="left")
        self.metric_box.bind("<<ComboboxSelected>>", lambda _: self.render())
        self.chart_info = ttk.Label(header, foreground=MUTED)
        self.chart_info.pack(side="right")
        self.plot = tk.Canvas(page, bg="white", highlightthickness=0, height=230)
        self.plot.pack(fill="both", expand=True, pady=(4, 0))
        self.plot.bind("<Configure>", lambda _: self.draw_chart())
        self.plot.bind("<Motion>", self.hover)
        self.plot.bind("<Leave>", lambda _: self.plot.delete("cursor"))

    def toggle_privacy(self):
        if self.hidden.get():
            self.cash_metric = self.metric.get()
            self.metric.set(RATE)
        else:
            self.metric.set(self.cash_metric)
        self.render()
        try:
            save_privacy(self.privacy_file, self.hidden.get())
        except OSError:
            self.bell()

    def set_records(self, rows, pending="", *, all_currencies=False):
        self.pending = pending
        self.data = defaultdict(list)
        self.daily = defaultdict(lambda: defaultdict(list))
        self.order_details = defaultdict(list)
        ordered = sorted(((stamp.astimezone(ET) if stamp.tzinfo else stamp.replace(tzinfo=ET), ccy, value)
                          for stamp, ccy, value in rows), key=lambda row: row[0].timestamp())
        mixed = all_currencies and len({ccy for _, ccy, _ in ordered}) > 1
        for stamp, ccy, value in ordered:
            if isinstance(value, OrderDetail):
                detail = value
            else:
                outcome = value if isinstance(value, ClosedOrder) else ClosedOrder(value, None)
                detail = OrderDetail(outcome, "", "", None, 0)
            self.order_details[stamp.date()].append((stamp, ccy, detail))
            self.data[ccy].append((stamp, detail.outcome))
            self.daily[ccy][stamp.date()].append(detail.outcome)
            if mixed:
                self.data[ALL_CURRENCIES].append((stamp, detail.outcome))
                self.daily[ALL_CURRENCIES][stamp.date()].append(detail.outcome)
        currencies = sorted(self.data,key=lambda c: (c!=ALL_CURRENCIES,c))
        self.ccy_box.configure(values=currencies)
        if self.currency.get() not in currencies:
            self.currency.set(next(iter(currencies), ""))

    def select_days(self, days, period, focus_month):
        self.days = days
        self.period.set(period)
        if focus_month:
            self.month = days[-1].replace(day=1)
            self.cal_canvas.yview_moveto(0)
        self.render()

    def render(self):
        selected = set(self.days)
        ccy = self.currency.get()
        mixed = ccy==ALL_CURRENCIES
        rows = [(stamp, v) for stamp, v in self.data.get(ccy, ()) if stamp.date() in selected]
        hidden = self.hidden.get()
        ratio_title = "仓位收益率盈亏比" if self.ratio_mode.get() == BY_RETURN else "金额盈亏比"
        self.ratio_heading.configure(text=ratio_title)
        self.table.heading("平均盈亏比", text=ratio_title)
        data = performance_metrics([v for _, v in rows], self.ratio_mode.get(), mixed=mixed)
        for widget, value in zip(self.summary_values, (data[5], data[6], str(data[0]), "已隐藏" if hidden else data[7])):
            widget.config(text=value if not self.pending else "—")
        net = None
        if not (hidden or mixed or self.pending):
            net = sum(order.pnl for _, order in rows if order.pnl is not None)
        self.summary_values[3].configure(fg=pnl_color(net))
        self.table.delete(*self.table.get_children())
        if rows:
            self.table.insert("", "end", values=("合计", *data[:-1], "已隐藏" if hidden else data[-1]))
        for day, amounts in sorted(self.daily.get(ccy, {}).items(), reverse=True):
            if day in selected:
                details = list(performance_metrics(amounts, self.ratio_mode.get(), mixed=mixed))
                if hidden:
                    details[-1] = "已隐藏"
                self.table.insert("", "end", values=(str(day), *details))
        self.metric_box.configure(values=(RATE,) if mixed else (CASH, RATE))
        if mixed:
            self.metric.set(RATE)
        intraday = len(self.days) == 1
        self.points = curve_points([(stamp, order.pnl) for stamp, order in rows], intraday, self.metric.get())
        self.chart_info.configure(text=("按平仓订单 · 美东时间" if intraday else "按美东日期") +
                                  (" · " + ccy if ccy else "") + (f" · {data[4]} 单盈亏缺值" if data[4] else "") +
                                  (" · 已隐藏金额刻度" if hidden and self.metric.get() == CASH else ""))
        self.render_order_details(data)
        self.draw_calendar()
        self.draw_chart()

    def draw_chart(self):
        cv = self.plot
        cv.delete("all")
        self.coords = []
        width, height = cv.winfo_width(), cv.winfo_height()
        if width < 120 or height < 70:
            return
        if not self.points:
            cv.create_text(width / 2, height / 2, fill=MUTED, text=self.pending or "所选周期没有已知盈亏的平仓单")
            return
        left, right, top, bottom = 86, width - 54, 19, height - 35
        rate = self.metric.get() == RATE
        ys = [float(value) for _, value in self.points]
        lo, hi = (0, 100) if rate else (min(0, min(ys)), max(0, max(ys)))
        if hi == lo:
            lo, hi = lo - 1, hi + 1
        def y(v):
            return bottom - (v - lo) * (bottom - top) / (hi - lo)
        for i in range(5):
            value = lo + (hi - lo) * i / 4
            cv.create_line(left, y(value), right, y(value), fill="#e1e7ef")
            if rate or not self.hidden.get():
                cv.create_text(left - 6, y(value), text=f"{value:.0f}%" if rate else f"{value:,.2f}", anchor="e", fill=MUTED)
        if not rate and self.hidden.get():
            cv.create_line(left, y(0), right, y(0), fill="#8999aa", dash=(3, 3))
            cv.create_text(left - 6, y(0), text="盈亏平衡", anchor="e", fill=MUTED)
        intraday = len(self.days) == 1
        xs = [stamp.timestamp() if intraday else stamp.toordinal() for stamp, _ in self.points]
        low, high = (xs[0], xs[-1]) if intraday else (self.days[0].toordinal(), self.days[-1].toordinal())
        def x(value):
            return left + (right - left) * ((value - low) / (high - low) if high != low else 0.5)
        self.coords = [(x(a), y(b)) for a, b in zip(xs, ys)]
        if len(self.coords) > 1:
            cv.create_line(*[v for p in self.coords for v in p], fill=BLUE, width=2)
        ends = [0, -1] if len(self.coords) > 1 else [0]
        for i in ends:
            px, py = self.coords[i]
            cv.create_oval(px-3, py-3, px+3, py+3, fill=BLUE, outline="")
        labels = ([(self.points[0][0], x(low))] if low == high else
                  [(self.points[0][0], left), (self.points[-1][0], right)] if intraday else
                  [(self.days[0], left), (self.days[-1], right)])
        for stamp, px in labels:
            cv.create_text(px, bottom + 14, text=stamp.strftime("%H:%M:%S" if intraday else "%Y-%m-%d"), fill=MUTED)

    def hover(self, event):
        self.plot.delete("cursor")
        if not self.coords:
            return
        i = min(bisect_left(self.coords, (event.x, -float("inf"))), len(self.coords)-1)
        if i and abs(self.coords[i-1][0]-event.x) < abs(self.coords[i][0]-event.x):
            i -= 1
        x, y = self.coords[i]
        stamp, value = self.points[i]
        fmt = "%H:%M:%S ET" if len(self.days) == 1 else "%Y-%m-%d"
        text = stamp.strftime(fmt)
        if self.metric.get() == RATE:
            text += f"   {value:.1f}%"
        elif not self.hidden.get():
            text += f"   {value:+,.2f} {self.currency.get()}"
        self.plot.create_line(x, 10, x, self.plot.winfo_height()-30, fill=BLUE, dash=(2, 3), tags="cursor")
        self.plot.create_oval(x-4, y-4, x+4, y+4, fill=BLUE, outline="white", tags="cursor")
        right = x > self.plot.winfo_width()/2
        label = self.plot.create_text(x + (-8 if right else 8), 10, text=text, anchor="ne" if right else "nw", fill=INK, tags="cursor")
        box = self.plot.create_rectangle(*self.plot.bbox(label), fill="white", outline="", tags="cursor")
        self.plot.tag_lower(box, label)
