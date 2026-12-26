# `$ID_ADP` — 预付账款

**类型/市场**：行业数据 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（金额类（推断：值按元；cn 偶带(亿)/(万)属命名遗留）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$ID_*`（行业均值 / 行业聚合）

取数：`cli.indicator.get("600519", "$ID_ADP")` · 多码 `cli.indicator.metrics("600519", ["$ID_ADP"])`
> ⚠️ **实测警示（2026-12-26 live）**：该码目录在册但现会话取数静默返 `None`，不可用于计算；目录口径修正随上游提取侧。


检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$ID_ADP")` / `cat.function("indicator.get")`。
