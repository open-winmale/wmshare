---
name: Data report / 数据异常反馈
about: 某个数字疑似不对——按此模板给全核对字段，减少来回追问 / A number looks wrong — provide the fields we need to verify
title: "[data] "
labels: question
assignees: ""
---

**指标码 / 接口名 / Metric code or API**
例如 `$PCT_PE_TTM_10Y_LAST`、`cli.kline.query_bars`、`cli.valuation.daily_basic`。
Metric code or facade call in question.

**标的与日期 / Symbol and date**
- symbol（如 `600519` / `index.hs300`）：
- 日期或报告期（如 `2026-12-11` / `2026-09-30`）：

**期望值 / Expected value**
你期望的数字是多少？**注明来源**（公告、交易所页、行情软件截图说明等）。
What value did you expect, and what is your source?

**实际值 / Actual value**
实际拿到的数字是多少？附**最小复现代码**：

```python
import wmshare

cli = wmshare.Client.from_env()   # 或 wmshare.Client(app_id=..., app_secret=...)
# 最小复现 / minimal reproduction
```

> 若怀疑取到的是旧数据，请一并给出 `query_last` / 快照类接口的返回作对照——
> 帮我们区分「缓存切片」与「源数据缺失」。

**凭证档位 / Credential tier**
- [ ] demo（`--demo` 离线样本）
- [ ] 免费档 / 免注册公共池
- [ ] 其他（请注明）

**环境 / Environment**
- SDK 版本：`python -c "import wmshare; print(wmshare.__version__)"`
- Python 版本：
- 操作系统：

**其他 / Additional context**
首次发现时间、是否可稳定复现、相关文档段落等。
First seen, reproducibility, related doc sections, etc.
