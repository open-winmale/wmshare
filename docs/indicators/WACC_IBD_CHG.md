# `$WACC_IBD_CHG` — WACC有息负债变动(亿)

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（金额类（推断：值按元；cn 偶带(亿)/(万)属命名遗留）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—
**量级守护**：`range = -1000000.0 ~ 1000000.0`（精选码实测声明，SDK 返回前校验，违例抛 `DataError`）

取数：`cli.indicator.get("600519", "$WACC_IBD_CHG")` · 多码 `cli.indicator.metrics("600519", ["$WACC_IBD_CHG"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$WACC_IBD_CHG")` / `cat.function("indicator.get")`。
