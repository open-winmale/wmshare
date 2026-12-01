# `$BOND_INITIAL_TRANSFER_PRICE` — 转股价格(元)

**类型/市场**：可转债 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（金额类（推断：值按元；cn 偶带(亿)/(万)属命名遗留）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$BOND_*`（可转债工具属性（条款/发行/转股））

取数：`cli.indicator.get("600519", "$BOND_INITIAL_TRANSFER_PRICE")` · 多码 `cli.indicator.metrics("600519", ["$BOND_INITIAL_TRANSFER_PRICE"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$BOND_INITIAL_TRANSFER_PRICE")` / `cat.function("indicator.get")`。
