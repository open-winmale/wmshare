# `$BETA_HS300` — 相对沪深300 Beta（口径警示：回归按日历日取样含周末零收益填充，Beta 系统性向 0 收缩，估值结论不可依赖；修复另行评估）

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（比率类（推断：值按小数，0.332=33.2%）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—

取数：`cli.indicator.get("600519", "$BETA_HS300")` · 多码 `cli.indicator.metrics("600519", ["$BETA_HS300"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$BETA_HS300")` / `cat.function("indicator.get")`。
