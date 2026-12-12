# IBKR 快捷期权 · Quick Options

**VincentWangCD** · Windows · v1.16.3

面向盈透证券的美股与指数期权交易和复盘工具，支持通过 TWS / IB Gateway 管理委托和持仓，通过 Flex 核对历史成交。

A Windows desktop tool for US equity and index options on Interactive Brokers. Use TWS or IB Gateway to manage orders and positions, and IBKR Flex to review executions.

[中文使用说明](#中文使用说明) · [English guide](#english-guide)

## v1.16.3 更新说明

相对 [v1.16.2](https://github.com/VincentWangCD1/ibkr-quick-options/releases/tag/v1.16.2)，本次增加了美东交易日统计和 5% 资金快捷档，并改进了窗口启动和连接检查。

- **按美东交易日复盘**　在成交记录页点击「美东交易日统计」，可查看交易日历、表现曲线、每日明细和逐单明细。可以选一个日期区间，也可以只选几个不连续的日期。窗口显示对应的北京时间，并随本地成交记录更新。
- **核对平仓盈亏**　同日同币种的同一订单拆分成交合并统计，已更正成交采用最新修订。可按金额或仓位收益率查看盈亏比。缺失盈亏单独标记，无法确认的开仓时间留空。展示或分享前可隐藏金额。
- **使用本地记录**　统计窗口读取本机已同步的成交。可从已连接的账户请求所选日期的成交，较早日期仍可用 Flex 补充。选取区间内的多个独立日期时，同步范围覆盖最早至最晚一天，展示只统计所选日期。
- **资金与连接**　资金比例增加 5% 按钮。下单工具默认 Client ID 为 `47`，保留 `7`、`71`、`72` 给行情抓取工具，使用这三个编号连接时会提示更换。已有配置请核对编号。
- **Windows 窗口**　再次启动会尝试唤回已有窗口。首次打开按可用桌面区域定位，工具栏和任务栏图标随源码提供。

**升级方法**　下载完整源码包并解压到新目录，按下面的步骤安装。保留旧目录及本地数据备份。新版新增了统计模块和图标，仅替换 `app.py` 会缺文件。首次体验可选「离线演示」。新增统计窗口目前使用中文。

## 中文使用说明

通过盈透证券 TWS 或 IB Gateway 查看美股与指数期权链、按预算选合约、管理持仓，并通过 IBKR Flex 同步历史成交。交易功能面向美元计价、合约乘数为 100 的标准期权。

启动时账户列表预选 **IBKR 实盘**，其后依次为 **IBKR 模拟盘** 和 **离线演示**。点击「连接 / 开始」才会连接所选模式。想先试用界面，可以选择离线演示，使用虚构行情和资金。

点窗口右上角的 **English** 切换为英文，点 **简体中文** 切回。工具会记住上次选择的语言。

## 下载安装

1. 在 Windows 安装 [64 位 Python 3.11](https://www.python.org/downloads/windows/)，安装时勾选 **Add python.exe to PATH**。
2. 点击 [**下载最新版**](https://github.com/VincentWangCD1/ibkr-quick-options/releases/latest)，在 **Assets** 中下载文件名以 `-source.zip` 结尾的源码包。右键 ZIP 选择「全部提取」，打开能看到 `install.bat` 的文件夹。
3. 双击 `install.bat`，等到出现 **Installation complete**。它会在当前目录创建 `.venv`，并按 `requirements.txt` 安装 ib_async、tzdata 和 Pillow。
4. 双击 `start.bat`。第一次可选「离线演示」并点击「连接 / 开始」。装好依赖后，离线演示可直接运行。

## 连接自己的 TWS 或 IB Gateway

1. 在同一台电脑启动 TWS 或 IB Gateway，选择模拟盘或实盘，完成登录。
2. TWS 打开 **File / Edit → Global Configuration → API → Settings**。中文界面通常为「全局配置 → API → 设置」。勾选 **Enable ActiveX and Socket Clients**。如需下单，取消 **Read-Only API**。保持本机连接，记下 **Socket port** 并应用。
3. 打开本工具的「账户设置」，选择和刚才登录一致的模拟盘或实盘，主机填 `127.0.0.1`。Client ID 填同一 TWS 会话中未被其他工具占用的正整数，避开 7、71 和 72。端口与平台显示值一致，常用默认值如下。

   | 平台 | 模拟盘 | 实盘 |
   | --- | ---: | ---: |
   | TWS | 7497 | 7496 |
   | IB Gateway | 4002 | 4001 |

4. 点击「连接 / 开始」，TWS 弹出本机 API 连接请求时确认。只有一个匹配账户时会自动识别，多个账户时从列表选择。检查窗口顶部的账户和模拟 / 实盘标识。期权下单和实时报价取决于账户权限。如果连接失败，先对照模式、端口、Client ID 和 TWS 的连接提示。[IBKR 官方设置教程](https://www.interactivebrokers.com/campus/trading-lessons/installing-configuring-tws-for-the-api/)

## 常用操作

- **开仓和加仓**　在期权链选择标的、到期日、交易类别和 Call / Put。「找档预算」可选可开仓资金的比例或固定美元金额。点击「按预算找档」查看合约、盘口、张数和费用，点击左侧比例按钮恢复普通选档。持仓页的「＋ 加仓」支持按张数、金额和原始本金比例。
- **快捷平仓**　持仓页有两排快捷平仓按钮。上排按市价平仓，下排按固定中间价平仓，均可对所选持仓逐笔平 25%、50% 或 100%。「中间价平全部」处理按钮上所示标的的全部期权持仓。每份合约以各自买一和卖一的均价挂限价单，按有效报价档位取整，多头卖出向上取整，空头买回向下取整。点击即提交，成交要等市场撮合。若该合约挂有本工具可撤的保护止损，快捷平仓会先撤止损，核对撤单期间的成交和剩余持仓，再提交仍需平掉的张数。未成交或只平掉部分持仓时，可按需要为余仓重新设置止损。右键菜单也可预览市价、限价或中间价平仓，再点确认。
- **止损**　成本倍数 1 为每份持仓成本，1.5 为成本的 1.5 倍。「亏损止损」内有 10% 到 70% 七档，点击某档即可为所选买方持仓全量挂出 DAY 止损。触发价为成本 ×（1 − 所选比例），向上对齐有效报价档，设置时核对当前买一。买一须高于新止损触发价。止损触发后按市价执行，实际成交可能偏离触发价。[IBKR 止损单说明](https://www.interactivebrokers.com/support/faq/content/37137174)
  例如成本 0.10、最小报价单位 0.01 时，10% 仅一档，30% 为三档。更便宜的合约可能因取整而无法表达 10%；工具会提示。
- **账户当日盈亏**　金额取自 TWS 的账户级当日盈亏，币种为账户基础币种。百分比以「当前净清算值 − 当日盈亏」估算期初净值。出入金、净值更新时间与 TWS 重置时间都可能影响对账。未收到数据时显示「—」。[IBKR 盈亏数据说明](https://www.interactivebrokers.com/docs/tws-api/doc/accounts/pnl)
- **成交复盘**　在「成交记录 / 盈亏」选预设范围或自定义起止日。列表按显示时区筛选，区间已实现盈亏按币种汇总。分批成交显示按张数加权的均价，可展开核对明细。顶部列出区间首笔成交，卡片上分别标出成交时间和期权到期日。
- **分享收益图**　点平仓行的「分享收益图」，可预览并导出竖版 PNG。上方显示工具版本，收益率下方是盈亏金额，买卖两行显示本次配对张数、均价和时间。点眼睛可隐藏金额、单价和张数，导出的图片与预览一致。
- **欢乐豆模式和本地记录**　欢乐豆模式隐藏账户与盈亏金额，持仓保留盈亏百分比。分享图不含账户编号，离线演示图会标明「离线演示」。`data/` 保存本机成交与设置，`logs/` 保存使用日志、周报和月报。

### 一键反手与持仓多选

在「持仓 / 平仓」选中买入的 Call 或 Put，点击市价平仓旁的 **一键反手**。工具先确认旧仓平掉，再用当时的行情选同一标的、到期日、交易类别的另一侧合约。例如，按平值买入 Call 后，即使标的上涨，反手也会买入此时的平值 Put。新版能从成交记录识别开仓档位。对旧版、TWS 或混合档位的持仓，工具按反手时原仓的实值、平值或虚值档位镜像选约。

在持仓行或表格下方的空白处按住鼠标左键，拖出选框，松开后会保留框中的持仓。按住 **Ctrl** 拖动可追加一组。也可以用 **Ctrl + 单击** 逐笔选择，或用 **Shift + 单击** 选择连续行。25%、50%、100% 平仓按钮对每笔所选持仓分别生效，卖方持仓也可买回。反手只接受买方持仓，可选一笔或多笔。所有所选原仓确认平掉后，工具读取券商最新可开仓资金，乘主界面所选比例，再按所选笔数等分。每笔在分配的预算内扣除滑点、费用预留后向下取整。平仓沿用原有保护单撤单与成交核对。若任一笔平仓未确认、预算不足一张或中途断线，后续委托停止，已提交的委托可在订单页核对。

### 持仓已有止损时

加仓成交后，原止损维持原来的张数和触发条件。持仓挂有受现有张数覆盖的独立卖出止损时，可以继续买入同一合约，也可以交易其他期权。

点 **一键保本损**（成本倍数为 1，或从持仓右键菜单选择）。工具读取券商回报的最新持仓均价和张数，预检新单，自动撤掉本工具给该合约挂的独立止损。确认旧单状态、期间成交和余仓后，再按最新每份成本向上取到有效报价档，为剩余全部张数挂 DAY 卖出止损，全程只需点击一次。摊低成本后，新保本价也可能降低。若原单已按目标价覆盖全部张数，再点一次会保留原单。

快捷平仓也能撤掉该合约的普通止损、止损限价、移动止损和移动止损限价。撤单期间已经成交的张数计入本次平仓目标。

## 同步历史成交

1. 在 IBKR 客户端门户启用 Flex Web Service，创建 Activity Flex Query。选「交易 → 执行」，包含所需品种和下单渠道，输出格式选 XML，勾选 **IB Execution ID**。
2. 在工具的「Flex 在线同步设置」填入自己的 Token 和 Query ID，报表原始时区按 IBKR 报表填写。例如报表用纽约时间，就选 `America/New_York`，列表仍可用北京时间显示。
3. 连接相应账户后选择日期范围，自选范围点击「应用日期」。工具先显示本地记录，再同步可用报表。起止日期均计入区间。IBKR 返回 1025 时，界面会显示下次重试时间；期间也可从门户下载 XML，点「导入 IBKR Flex 报表…」导入。[IBKR Flex 文档](https://www.interactivebrokers.com/docs/web-api/flex-web-service/error-codes)

<img src="assets/share-example.png" width="310" alt="虚构的两张期权平仓复盘，展示收益率、金额、买卖张数和时间">

## 离线测试与署名

安装依赖后，可在项目目录的 PowerShell 中运行 `.\.venv\Scripts\python.exe run_checks.py`。测试使用合成数据。

项目与收益图署名 **VincentWangCD**。头像角色为《怪盗圣少女》，[同画面美术参考](https://www.bilibili.com/list/ml2402955045?bvid=BV1qs411B7KG&oid=4659227)。本项目由社区独立开发。

## English guide

## What's new in v1.16.3

- Open **美东交易日统计** from execution history to review a calendar, performance curves, daily results and closed orders by New York date. Select a range or individual dates. The new statistics window currently uses Chinese labels.
- Review split fills grouped by order, day and currency. The latest execution revision wins. Compare wins and losses by amount or position return, inspect available entry times and hide amounts. Unknown results stay separate.
- The view reads synchronized records locally. Request a date range for the connected account or use Flex for older executions. For nonconsecutive dates, synchronization covers the entire span while the view counts only selected dates.
- The cash presets now include **5%**. The order tool defaults to Client ID `47` and rejects `7`, `71` and `72`, reserved for data tools. Check any saved connection settings.
- Launching again brings the existing window forward when possible. Initial placement respects the Windows work area.

**Upgrading from v1.16.2** — Back up local data and extract the [full source package](https://github.com/VincentWangCD1/ibkr-quick-options/releases/latest) into a new folder. Follow the installation steps below. The new modules and icons are required. Choose Offline Demo to try the interface without connecting to a broker.

A bilingual Windows desktop tool for US equity and index options on Interactive Brokers. Browse option chains, size entries by budget, manage positions through TWS or IB Gateway, and review execution history with IBKR Flex. The trading workflow supports standard USD options with a 100 multiplier.

The account selector starts on **IBKR Live**, followed by **IBKR Paper** and **Offline Demo**. Click **Connect / Start** to connect to your selection. To try the interface with synthetic quotes and funds, select Offline Demo first.

Click **English** in the top-right corner to switch the running tool to English. Click **简体中文** to switch back. Your choice is remembered on this computer.

## Install on Windows

1. Install 64-bit Python 3.11 from [python.org](https://www.python.org/downloads/windows/). Select **Add python.exe to PATH** in the installer.
2. Download the source ZIP from the repository's **Releases** or **Code → Download ZIP**. Extract it to a writable folder. Open the folder containing `install.bat`.
3. Double-click `install.bat`. It creates a local `.venv` and installs the pinned dependencies in `requirements.txt`, including ib_async, tzdata and Pillow. Wait for **Installation complete**.
4. Double-click `start.bat`. Select **Offline demo (simulated quotes)** and click **Connect / Start** to try the workflow. Offline mode works without TWS or an IBKR account after installation.

## Connect TWS or IB Gateway

1. Start TWS or IB Gateway on the same Windows PC, select **Paper Trading** or **Live Trading**, and finish signing in.
2. In TWS, open **File / Edit → Global Configuration → API → Settings** (menu names vary by layout). Enable **Enable ActiveX and Socket Clients**. To submit orders, clear **Read-Only API**. Keep localhost access and enter the configured **Socket port** below. Apply the settings.
3. In Quick Options, open **Account / Disconnect**, choose IBKR paper or live to match the session, and use host `127.0.0.1`. Enter a unique positive **Client ID** other than 7, 71 or 72 and the same port. TWS defaults are **7497 paper / 7496 live**. IB Gateway defaults are **4002 paper / 4001 live**. The value shown by your running platform takes precedence.
4. Click **Connect / Start** and approve the local API connection if TWS asks. With one matching account the tool selects it. With multiple accounts it asks you to select one. Check the connection banner. Option order permissions and real-time quotes depend on your IBKR account. For connection errors, check mode, port, client ID and TWS's API prompt. [IBKR setup guide](https://www.interactivebrokers.com/campus/trading-lessons/installing-configuring-tws-for-the-api/)

## Use the tool

- **Entry.** Choose the symbol, expiry, trading class and Call/Put. Use a percentage of available opening funds or a fixed USD budget in **Strike budget**, then **Find by budget** to locate a contract. Review bid/ask, quantity and terms before submitting. Clicking a percentage preset exits budget search.
- **Positions.** Direction arrows indicate exposure to the underlying. Use **＋ Add…** to add by quantity, USD amount or a percentage of initial capital. The top row offers market closes. The row below submits fixed midpoint limits for 25%, 50% or 100% of each selected position. **Mid close all** targets every option position on the symbol shown on the button. Each limit uses that contract’s current bid/ask midpoint, rounded up to a valid tick for sells or down for buys. The order can remain open until the market reaches its price. If the button says **Cancel stop and close**, it cancels only the identified protection for that contract, waits for the broker, rechecks the holding, then submits the exit. The context menu opens a preview with one confirmation. After a partial exit or an unsuccessful replacement, check the remaining position and reset protection as needed.
- **Stops.** A cost multiple of 1 uses the per-unit entry cost, 1.5 uses 150% of cost. The loss menu offers 10% to 70% in ten-point steps. Choosing a preset requests a DAY stop for the entire selected long position. The trigger is cost × (1 − loss fraction), rounded up to a valid tick. The current bid must be above the proposed stop trigger. Stop execution can differ from the trigger price. [IBKR stop orders](https://www.interactivebrokers.com/support/faq/content/37137174)
  For a 0.10 entry and a 0.01 minimum tick, 10% is one tick and 30% is three. The tool flags a preset that rounds back to entry.
- **Account daily P&L.** Uses TWS account-level daily P&L in the account's base currency. The displayed percentage estimates starting equity as current net liquidation minus daily P&L. Cash transfers, stale values and TWS reset times can affect comparison with a statement. An unavailable figure is displayed as a dash. [IBKR P&L API](https://www.interactivebrokers.com/docs/tws-api/doc/accounts/pnl)
- **Execution history.** Choose a preset or enter a start and end date. The display timezone determines which fills fall in the range. Realized P&L is summed per currency. Expand an order to inspect partial fills. The summary identifies the first visible fill. Cards label the fill timestamp and the option expiry separately.
- **Share cards.** Open a closing order’s share card to preview or save a portrait PNG. It includes the app version, the return percentage above the realized amount, and the matched quantity, price and time on each available leg. Use the eye button to hide amounts, prices and quantities in both the preview and the saved image.
- **Privacy.** **Happy Beans** masks account and P&L amounts. Share images omit account identifiers. The demo marks its images. The tool stores execution history in `data/` and usage logs and periodic summaries in `logs/`.

### Reverse a position or select several positions

In **Positions / Close**, select a long call or put and click **Reverse** beside the market close button. After the original position closes, the app selects the opposite option on the same underlying, expiration and trading class using a fresh underlying price. A call bought at the money reverses into a put that is at the money at the time of reversal. If the original strike selection is unknown or the position combines different entry depths, the app mirrors its current moneyness and depth.

Drag with the left mouse button from a position or the blank area below to select the rows inside the box. Hold **Ctrl** while dragging to add a group. **Ctrl + click** selects individual rows and **Shift + click** selects a range. The 25%, 50% and 100% close buttons apply to each selected position, including short positions. Reverse accepts one or more long positions. Once all selected positions are confirmed flat, the app applies the main screen’s percentage once to the broker’s refreshed available cash and splits that budget equally across the selections. Each order rounds down with room for fees and slippage. Closing uses the existing protective-stop cancellation and fill checks. If a close remains unconfirmed, a budget cannot cover one contract, or the connection drops, the sequence stops. Check the Orders tab for orders already submitted.

### Trading while a stop is working

After an add fills, the original stop keeps its quantity and trigger terms. A covered, independent sell stop allows you to buy more of the same contract or trade another option.

Click **Break-even stop** with the cost multiple set to 1, or use the position’s context menu. Quick Options reads the latest average cost and quantity from the broker, checks the proposed order and cancels the independent stops it placed on that contract. Once it confirms their final status, intervening fills and the remaining position, it submits a DAY sell stop for the remaining contracts at the current per-unit cost rounded up to a valid tick. Averaging down can lower the new trigger. A second click keeps a working stop that already covers the position at the target price.

Quick exits recognize stop, stop-limit, trailing-stop and trailing-stop-limit orders. Fills during cancellation count toward the requested exit quantity.

## Sync execution history

1. Enable Flex Web Service in IBKR Client Portal. Create an Activity Flex Query with Trades → Executions, **IB Execution ID**, your desired asset classes and order channels, and XML output.
2. Enter your Flex token and query ID in the app's Flex settings. Set the statement timezone to the timezone used in the report. A New York statement can be viewed in Beijing time.
3. Connect to the matching account, then select a preset or apply a custom date range. Both dates are inclusive. The app displays local fills and automatically syncs available reports. If IBKR returns 1025, the app displays its next retry time. You can also download the query as XML in Client Portal and import it in the app. [IBKR Flex error codes](https://www.interactivebrokers.com/docs/web-api/flex-web-service/error-codes)

<img src="assets/share-example.png" width="310" alt="Offline demo recap for two option contracts, showing return, amount, quantities and timestamps">

## Offline checks and credits

From PowerShell in the extracted folder, run `.\.venv\Scripts\python.exe run_checks.py` after installation. These tests use synthetic data.

Project and share-card signature: **VincentWangCD**. The avatar depicts *Saint Tail*. [Artwork reference](https://www.bilibili.com/list/ml2402955045?bvid=BV1qs411B7KG&oid=4659227). This community tool is independent of Interactive Brokers.
