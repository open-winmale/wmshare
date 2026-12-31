# `$BOND_ISSUANCE_RATE_LAST` — 最新发行债券付息率

**类型/市场**：可转债 · cn
**单位/换算**：—（比率类（推断：值按小数，0.332=33.2%）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$BOND_*`（可转债工具属性（条款/发行/转股））

取数：`cli.indicator.get("600519", "$BOND_ISSUANCE_RATE_LAST")` · 多码 `cli.indicator.metrics("600519", ["$BOND_ISSUANCE_RATE_LAST"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$BOND_ISSUANCE_RATE_LAST")` / `cat.function("indicator.get")`。
