# `$ORG_INDUSTRY_INDEX` — （上游 cn 为 XS 表达式残片，未登记中文名）

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**上游 cn（原样）**：`+ m_ref_info.industry_l3_symbol`
**单位/换算**：—（文本类（推断：非数值，不做量级守护）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—

取数：`cli.indicator.get("600519", "$ORG_INDUSTRY_INDEX")` · 多码 `cli.indicator.metrics("600519", ["$ORG_INDUSTRY_INDEX"])`
> **值域形态**：`industry.SXX` 形态，可直传 `cli.index.trend`。在 `screener.query` / `INDEX_QUERY_SPEC` 的判据里必须与键等值——写中文名**不报错但静默命中 0 行**。

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$ORG_INDUSTRY_INDEX")` / `cat.function("indicator.get")`。
