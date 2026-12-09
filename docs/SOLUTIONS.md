# 三大方案：财报解读 / 可转债全景 / 股息全景

> 三个高频投研场景的完整取数方案。每节给「数据面 → 分步流程 → 产出物 → EC 量级 →
> 口径坑位 → 可运行示例」六段，命令与指标码均可先经内置接口目录核对：

```python
import wmshare
cat = wmshare.load()
cat.search("财报")                      # 函数 + 指标码混合检索
cat.function("valuation.daily_basic")   # 目录函数的参数 / 返回 / 示例合同
```

> 全部率值=小数（0.0396 = 3.96%）、金额=元、量=股；EC 数字为实测量级，仅供取舍，
> 实际以 `cli.cost_estimate(...)` 与平台计量为准。

## 目录

- [1. 财报解读：从三表到附注穿透](#1-财报解读从三表到附注穿透)
- [2. 可转债全景：面板 → 事实包 → 图文](#2-可转债全景面板--事实包--图文)
- [3. 股息全景：发现 → 研判 → 跟踪 → 验证](#3-股息全景发现--研判--跟踪--验证)

---

## 1. 财报解读：从三表到附注穿透

### 1.1 数据面

| 步骤 | 接口 | 返回 |
|---|---|---|
| 三表结构 | `cli.statements.balance / income / cashflow` | 行 `{k: 披露科目原文, cn, vals: {期次: 值}}`，报表原币 |
| 比率速查 | `cli.statements.indicators` | 主要指标宽表（ROE/EPS 等），不必从科目行手拼比率 |
| 审计意见 | `cli.statements.audit` | `{年份: 意见}`（仅 cn） |
| 附注穿透 | `cli.statements.notes(sym, code, period=)` | 单科目单期的附注卡（含 rows/unit_note/page） |
| 附注覆盖 | `cli.statements.notes_index(sym)` | 该司哪些科目哪些期已入库 |
| 会计政策 | `cli.statements.policies(sym, period=)` | 政策卡 + 跨期历史卡（供 diff） |
| 科目映射 | `wmshare.statements_adapter.StatementsAdapter` | 行键 → 科目/单位/口径反查 |

三表与指标同源 `fin_*` 宽表（季度粒度、披露原币），cn/hk/us 三市场；附注与会计政策仅 A 股。

### 1.2 四段式流程

1. **三表结构**——一次拉全，看清资产结构、收入构成、现金流类型：

   ```python
   import wmshare

   cli = wmshare.Client.from_env()
   # period="both"：同一批季度文档只付一遍读取钱，比 annual+quarter 两次调用省约 1/4
   views = cli.statements.income("600519", years=5, period="both")
   annual, quarter = views["annual"], views["quarter"]
   ```

   期次键：年报档为纯年份（`2024`），季报档为 `2026-Q1`（连字符口径）。

2. **指标趋势**——比率别自己拼，先看指标宽表：

   ```python
   ind = cli.statements.indicators("600519", years=10)   # ROE / EPS / 毛利率等披露原文列
   ```

   更多派生比率（杜邦、增速、行业分位）走指标码：
   `cli.indicator.get("600519", "$ROE_TTM_LAST")`，全量码查
   [INDICATORS.md](INDICATORS.md)。

3. **现金流质量**——经营现金流与净利润背离是财报排雷的第一信号：

   ```python
   cf = cli.statements.cashflow("600519", years=5)
   # 与 income() 按期次键对齐后，比「经营活动现金流净额 vs 归母净利润」
   ```

   比率速查先看 `indicators()` 是否已供；审计意见用 `cli.statements.audit("600519")`
   做非标意见年份筛查。

4. **附注与政策穿透**——数字背后的口径、会计估计变更、关联方：

   ```python
   cov = cli.statements.notes_index("600519")          # 先探覆盖（高成本，见 1.4）
   card = cli.statements.notes("600519", "MFNS", period="2025-12-31")   # 货币资金附注
   pol = cli.statements.policies("600519", period="2025-12-31")
   ```

   `notes` 的 `code` 认目录码（`MFNS`/`IO`/`PPE`，前面加 `$` 也认）也认中文名（"货币资金"）；
   `found=false` = 该科目该期尚未入库，**勿外推**。合计行以 `item == "合计"` 识别。

### 1.3 产出物

行表直接落成品（口径表头随文件走）：

```python
# noexec: 依赖上文各块定义的 annual / ind / cf
from wmshare import export

export.write_bundle(
    {"income_annual.md": annual, "indicators.md": ind, "cashflow.md": cf},
    "./report/",                       # 附 manifest.json
)
```

### 1.4 EC 量级（取舍用，实测口径）

| 调用 | EC |
|---|---|
| 三表 / 指标（5 年） | 千级，随期数线性 |
| `period="both"` | 比两次调用省约 1/4 |
| `statements.notes` 显式传 `period` | ≈1.4 万/次 |
| `statements.notes` 缺省期（先跑全量角标解析） | ≈68 万/次（**例行查询务必显式传期**） |
| `statements.notes_index` 全量角标 | ≈97 万/次（勿循环/并发调用） |
| `statements.policies` | ≈3.8 万~7.3 万/次 |

### 1.5 口径坑位

- **金融业 32 个恒空键**：保险/分保、证券手续费子项、银行利息分项等在宽表中键存在但恒 0
  （报表只披露聚合行，或摄取未映射）。消费改用聚合键（银行 `interestIncome` 族、证券
  `netIncomefromFeesandCommissions`），完整映射见
  [STATEMENTS_GOVERNANCE.md](STATEMENTS_GOVERNANCE.md) §9.1。
- **列名不翻译**：`k` 是各市场披露科目原文，跨市场对比需自行映射（`StatementsAdapter` 可反查）。
- **附注覆盖不均匀**：以 `notes_index`/`found` 为准，不做「应有尽有」的假设。
- **组合门面不含量级守护**：`statements` 族是组合门面，不走目录合同的单位换算与守护层，
  口径以返回为准。

### 1.6 可运行示例

- [examples/11_statements_tour.py](../examples/11_statements_tour.py)——三表科目行结构、合并 vs 母公司、审计意见
- [examples/34_financial_notes_policy.py](../examples/34_financial_notes_policy.py)——附注点查与会计政策卡
- [examples/16_metric_adapter.py](../examples/16_metric_adapter.py)——按分类找码、判断能否同批取

---

## 2. 可转债全景：面板 → 事实包 → 图文

### 2.1 数据面

| 步骤 | 接口 | 返回 |
|---|---|---|
| 全市场面板 | `cli.cbond.board()` | 快照行 + 每债最新条款事件 + 盘中债价 + `callHits` + `resetFloor` |
| 最新快照 | `cli.cbond.latest_quotes()` | 每债最新一行，`outstanding` 判在市 |
| 条款事件 | `cli.cbond.event_list()` / `cbond.query(sym)` | 下修/强赎/回售等 9 类事件流 |
| 单债日 K | `cli.cbond.bars(sym, n=)` | 行式 DataFrame，date 升序，量=张 |
| 正股联动 | `cli.cbond.of_stock(sym)` | 正股名下全部转债 |
| **日更事实包** | `cli.cbond.daily(top_n=, budget=)` | 三层口径 + 三道闸 + 七态强赎 + 五态下修 + 事件日历 |
| **成稿 / 出图** | `cli.cbond.article(payload)` / `cbond.figures(payload, dir)` | 源稿 Markdown + 公众号稿；PNG 图（需 `wmshare[figures]`） |

纯计算内核在 `wmshare.cb`（`valuation` 双低/YTM/纯债价值、`rules` 状态机、`facts` 事实包），
自备数据时不联网、不计 EC。

### 2.2 流程

一条命令跑完一期日更（取数 → 三道闸 → 事实包 → 成稿 → 出图）：

```bash
wmshare cbond daily --out ./cb/          # 落 facts.md + 成稿 + 图 + manifest.json
```

只要数据、不要成稿：

```python
payload = cli.cbond.daily(top_n=20)      # 事实包：facts / gates / states / top / calendar
print(payload["coverage"]["requests_made"], payload["coverage"]["budget"])
```

自建报告时按需取下三层：

```python
rows   = cli.cbond.board()               # 全市场面板（含已退出合约档案行，判在市看 bondPrice/premiumRatio）
events = cli.cbond.event_list()          # 条款事件全量（截断会算错下修状态）
```

### 2.3 产出物

- `facts.md` 事实包 + `day<as_of>_cb_article.md` 源稿 + 图片 + `manifest.json`（`--out` 一次落盘）
- 范例（真实产物，可直接看结构）：[samples/cbond_daily_report.md](samples/cbond_daily_report.md)

### 2.4 EC 量级

`daily()` 的请求数**不是固定三次**：面板 1 次 + 条款事件 1 次 + 全表日 K 按 120 只/批 +
收益率曲线 1 次，`budget`（缺省 60）是硬上限，超限即中止而不是静默降级；
实际请求数读 `coverage.requests_made`。单债 `bars` 百级 EC，`article`/`figures` 是本地计算零 EC。

### 2.5 口径坑位

- **双低 = 债价 + 转股溢价率 × 100**；`premiumRatio` 是小数（0.0702 = 7.02%）。
- **「在市」判定**：快照行 `bondPrice` 与 `premiumRatio` 均非空；全表含已退出合约。
- **`callHits`** 是服务端 30 交易日窗「正股收盘 ≥ 强赎触发价」天数，**不能拿单日价判定强赎**。
- **三道闸**：G1 价格有效性（无报价/到期/无规模）、G2 正股 ST/退市风险、G3 已满足或临近强赎 +
  剩余年限不足；全过才进候选池，被剔除的债也留在全表并标原因。
- **债底不是地板**：纯债价值按 AAA 曲线贴现、未计信用风险，违约时归零。
- **成稿禁现造数字**：`article()` 的每个数字都取自事实包 `value_text`，缺条目抛
  `LookupError` 而不是补猜测值。

### 2.6 可运行示例

- [examples/14_cbond_double_low.py](../examples/14_cbond_double_low.py)——手工算双低 + 管线段成稿
- [docs/notebooks/cb_double_low.ipynb](notebooks/cb_double_low.ipynb)——双低榜 + 强赎下修观测 + 通道拨测

---

## 3. 股息全景：发现 → 研判 → 跟踪 → 验证

### 3.1 数据面

| 步骤 | 接口 | 返回 |
|---|---|---|
| 发现（全市场） | `cli.dividend.rating(top_n=, grade=, industry=, min_yield=)` | 信封，行含四维 `score` + `dividend_score` + `gate_pass` |
| 研判（单票） | `cli.dividend.diagnose(symbols)` | 评分逐项解释 + 静态下限复原 + 榜内位置 |
| 跟踪（日历） | `cli.dividend.calendar(cal_from, cal_to, codes=)` | 公告/登记/除息/到账四日期事件 |
| 验证（拆解） | `cli.dividend.decomp(symbols, years=)` | 总收益 − 价格收益 = 股息贡献 + 逐年表 |
| 单票快查 | `cli.dividend.yield_ttm` / `payout_ttm` / `screen_quality` | 标量 / 布尔 |

评分真值在服务端 `sys/income`（与产品收息页、SkillHub 收息技能共享同一事实源）——
**禁止用其他接口的字段自算评分或重排榜单**。

### 3.2 四步闭环（每步一次调用，批量优先）

```python
import wmshare

cli = wmshare.Client.from_env()

# ① 发现：全市场一次取数（不要现场重算评分）
board = cli.dividend.rating(top_n=20, min_yield=0.04)
if not board["ok"] and board.get("error") == "COLD_CACHE":
    raise SystemExit("收息榜 cron 未就绪（每交易日 16:50 / 19:40 物化），稍后重试")

# ② 研判：原生批量，勿逐票循环
diag = cli.dividend.diagnose(["600900", "600519"])

# ③ 跟踪：分红日历（窗口内任一日期命中即返回）
cal = cli.dividend.calendar("2026-12-01", "2026-12-31")

# ④ 验证：≤10 票，N 年持有收益拆解
dec = cli.dividend.decomp(["600900"], years=10)
```

### 3.3 产出物

```bash
wmshare income --top-n 20 --diagnose 600900,600519 \
  --calendar 2026-12-01 2026-12-31 --out ./income/
# 落 rating.md / diagnose.md / calendar.md + manifest.json
```

### 3.4 EC 量级

| 调用 | EC |
|---|---|
| `rating`（top20 全量 / 行业过滤早停） | ≈5.4 万 / ≈1.7 万 |
| `diagnose`（每票，原生批量） | ≈1 万（deep 档 `include_history=True` 每票 +1.8 万） |
| `calendar`（当月） | ≈2 万 |
| `decomp`（每票，热态） | ≈1 万；**首次查某票有冷物化尖刺（约 20 万）**，复查即热 |

### 3.5 口径坑位

- **`dividend_score` 是复合排序分**（0.6×TTM + 0.4×近 3 年最低），**不得表述为股息率**。
- **TTM 有两个口径**：`$BONUS_RATE_TTM_LAST` 是报告期 LTM，`_REAL` 才是滚动 12 个月
  （按除息日、只算已实施）。写「TTM 股息」默认滚动 12 个月；报告期口径必须写全称。
- **本次股息率 ≠ TTM 股息率**：`dps / 现价` 只看当笔方案，与过去 12 个月多次分红不可横比。
- **B 股须剔除**：`900`/`200` 开头为外币计价，人民币 dps 直接相除会得到虚高假股息率。
- **`flags` 硬修正必须透传**：`payout_danger`（支付率 >100%）、`decaying_high_yield`（衰退式高息）、
  `verify_data`（TTM >12% 复核）、`floor_blind`（静态下限数据盲区）。
- **红利指数**估值/定投回测不属本方案：用 `cli.index.trend` / `cli.backtest.run`。

### 3.6 可运行示例

- [examples/19_income_rating.py](../examples/19_income_rating.py)——排行 → 诊断 → 日历 → 拆解闭环
- [examples/05_dividend_screener.py](../examples/05_dividend_screener.py)——分红质量筛选与票级批量
- [examples/17_prr_dividend_screen.py](../examples/17_prr_dividend_screen.py)——三维红利排雷

---

## 与开放平台文档的对应

上表每个接口在开放平台都有独立页（参数表、输出字段、真实网关响应、在线测试）：
`https://open.winmale.com/sdk-api/<命名空间>/<方法>`，例如
`https://open.winmale.com/sdk-api/statements/income`。
本章的方案页给「串起来怎么做」，接口页给「单个接口怎么调」。
