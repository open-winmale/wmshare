# `$BETA` — Beta(WACC)（市场中性 1.0；个股回归接线另批，DCF/WACC 结论不可依赖）

**类型/市场**：股票指标码 · cn
**单位/换算**：—（比率类（推断：值按小数，0.332=33.2%）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—
**量级守护**：`range = 0 ~ 5`（精选码实测声明，SDK 返回前校验，违例抛 `DataError`）

取数：`cli.indicator.get("600519", "$BETA")` · 多码 `cli.indicator.metrics("600519", ["$BETA"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$BETA")` / `cat.function("indicator.get")`。
