# `$WACC` — （上游 cn 为 XS 表达式残片，未登记中文名）

**类型/市场**：股票指标码 · cn
**上游 cn（原样）**：`* $RSE +($MV / $CR_CM / $EV) *($FE / $IBD) *(1 - $TAXR)`
**单位/换算**：—（比率类（推断：值按小数，0.332=33.2%）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—
**量级守护**：`range = -1 ~ 1`（精选码实测声明，SDK 返回前校验，违例抛 `DataError`）

取数：`cli.indicator.get("600519", "$WACC")` · 多码 `cli.indicator.metrics("600519", ["$WACC"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$WACC")` / `cat.function("indicator.get")`。
