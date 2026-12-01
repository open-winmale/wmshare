# `$FC_NP_DISPERSION` — 预测分歧度=(乐观-悲观)/中位数（>0.3代表机构意见严重不一致，预测噪声大）

**类型/市场**：股票指标码 · cn
**单位/换算**：—（文本类（推断：非数值，不做量级守护）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—

取数：`cli.indicator.get("600519", "$FC_NP_DISPERSION")` · 多码 `cli.indicator.metrics("600519", ["$FC_NP_DISPERSION"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$FC_NP_DISPERSION")` / `cat.function("indicator.get")`。
