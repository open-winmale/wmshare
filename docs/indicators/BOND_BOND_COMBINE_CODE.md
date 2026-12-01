# `$BOND_BOND_COMBINE_CODE` — 债券组合代码

**类型/市场**：可转债 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（文本类（推断：非数值，不做量级守护）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$BOND_*`（可转债工具属性（条款/发行/转股））

取数：`cli.indicator.get("600519", "$BOND_BOND_COMBINE_CODE")` · 多码 `cli.indicator.metrics("600519", ["$BOND_BOND_COMBINE_CODE"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$BOND_BOND_COMBINE_CODE")` / `cat.function("indicator.get")`。
