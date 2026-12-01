# `$INDEX_PERCENT_WEEK_LAST` — 指数最新周涨跌幅(%)

**类型/市场**：指数及 ETF · cn
**单位/换算**：—（比率类（推断：值按小数，0.332=33.2%）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$INDEX_*`（指数层行情与估值）

取数：`cli.indicator.get("600519", "$INDEX_PERCENT_WEEK_LAST")` · 多码 `cli.indicator.metrics("600519", ["$INDEX_PERCENT_WEEK_LAST"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$INDEX_PERCENT_WEEK_LAST")` / `cat.function("indicator.get")`。
