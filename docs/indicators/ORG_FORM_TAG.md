# `$ORG_FORM_TAG` — 企业组织形式(央企子公司/地方国有企业/大型民企/中小微民企/其他企业)

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（文本类（推断：非数值，不做量级守护）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—

取数：`cli.indicator.get("600519", "$ORG_FORM_TAG")` · 多码 `cli.indicator.metrics("600519", ["$ORG_FORM_TAG"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$ORG_FORM_TAG")` / `cat.function("indicator.get")`。
