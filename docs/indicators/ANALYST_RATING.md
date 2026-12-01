# `$ANALYST_RATING` — 综合评级(买入/增持/中性/减持/卖出)

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（文本类（推断：非数值，不做量级守护）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—

取数：`cli.indicator.get("600519", "$ANALYST_RATING")` · 多码 `cli.indicator.metrics("600519", ["$ANALYST_RATING"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$ANALYST_RATING")` / `cat.function("indicator.get")`。
