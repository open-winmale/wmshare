# `$IDW_BETA_HS300` — 相对沪深300 Beta（口径警示：回归按日历日取样含周末零收益填充，Beta 系统性向 0 收缩，估值结论不可依赖；修复另行评估）

**类型/市场**：指数及 ETF · 未声明（以 `cat.search` 为准）
**单位/换算**：—（倍数类（推断：值按倍，如 PE=15）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$IDW_*`（指数加权口径（等权 / 市值加权））

取数：**index 会话码**（scope=index），个股 `indicator.get("600519", "$IDW_BETA_HS300")` 不可调用（服务端 undefine，SDK 现本地拦截）——经指数门面消费（`cli.index.trend` 等），口径看 `cat.metric("$IDW_BETA_HS300")`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$IDW_BETA_HS300")` / `cat.function("indicator.get")`。
