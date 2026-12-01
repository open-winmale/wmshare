# `$PCT_PB_TTM_10Y_LAST` — PB(TTM) 10年分位

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（分位类（推断：值按小数 0–1）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$PCT_*`（个股指标历史分位（0=最低 1=最高））
**量级守护**：`range = 0 ~ 1`（精选码实测声明，SDK 返回前校验，违例抛 `DataError`）

取数：`cli.indicator.get("600519", "$PCT_PB_TTM_10Y_LAST")` · 多码 `cli.indicator.metrics("600519", ["$PCT_PB_TTM_10Y_LAST"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$PCT_PB_TTM_10Y_LAST")` / `cat.function("indicator.get")`。
