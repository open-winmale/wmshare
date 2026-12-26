# `$IDW_INDEX_LEVEL_1000` — rebased指数水平(基日1000点)

**类型/市场**：指数及 ETF · 未声明（以 `cat.search` 为准）
**单位/换算**：—（文本类（推断：非数值，不做量级守护）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$IDW_*`（指数加权口径（等权 / 市值加权））

取数：**index 会话码**（scope=index），个股 `indicator.get("600519", "$IDW_INDEX_LEVEL_1000")` 不可调用（服务端 undefine，SDK 现本地拦截）——经指数门面消费（`cli.index.trend` 等），口径看 `cat.metric("$IDW_INDEX_LEVEL_1000")`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$IDW_INDEX_LEVEL_1000")` / `cat.function("indicator.get")`。
