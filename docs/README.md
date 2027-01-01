# 文档导航

wmshare 的文档按「教程 / 怎么做 / 参考 / 解释」四层组织
（[Diátaxis](https://diataxis.fr/) 文档框架），各层不混写。
按你的目标选入口：

| 我想… | 去哪 | 说明 |
|---|---|---|
| 5 分钟装好并跑通第一行 | [README](../README.md) | 店面：数据资产标语、三层入口、12 章数据表（深链到开放平台接口页）、示例与截图、上手教程 |
| English docs | [README.en.md](../README.en.md) · [QUICKSTART_EN.md](QUICKSTART_EN.md) · [MCP_EN.md](MCP_EN.md) · [ERRORS_EN.md](ERRORS_EN.md) | English overview / quickstart with single API key & MCP setup / MCP stdio + hosted endpoint + env vars / error codes, quota and auth handling |
| **做一个完整的分析（财报/转债/股息）** | [SOLUTIONS.md](SOLUTIONS.md) | 三大方案：数据面 → 分步流程 → 产出物 → EC → 口径坑位 → 可运行示例 |
| 看成品长什么样 | [samples/](samples/README.md) | 真实报告样例（含数据截止日与一键复现命令） |
| 系统学一遍（可运行课程） | [examples/](../examples/README.md) | 65 个编号示例：离线优先、CI 全覆盖、输出带单位注释 |
| 完成某个具体任务 | [GUIDE.md](GUIDE.md) | 单票菜谱、完整意图表（§2.7）、全市场与行业（含指数/行业估值历史算法）、批量取数、多市场、pandas、公告订阅 |
| 查指标码（全量导航） | [INDICATORS.md](INDICATORS.md) | 全量指标码按数据类型分章：概览/股票行情/股票指标/行业/指数及ETF/宏观/期货/可转债/港美，含命名语法、死码警示与场景速查（生成物） |
| 按分类找指标、判断能否组合 | [METRIC_ADAPTER.md](METRIC_ADAPTER.md) | 可选适配层：scope/topic 找码、确定性组合组、扁平码单独取、口径/周期/单位边界 |
| 理解财报提取面口径与科目映射 | [STATEMENTS_GOVERNANCE.md](STATEMENTS_GOVERNANCE.md) | 三轴治理：三面键名映射（科目注册表）、双轨原则（认证三表 vs 提取原文）、单位语义与恒等式守护 |
| 查某个接口的参数与返回 | [API.md](API.md) | 286 个核心接口 + 24 个组合接口参考（生成物，按资产类别分章：行情与选股/可转债/指数/期货/宏观/财务/披露/港美/参考，每接口一节含参数表/输出字段/示例）；逐接口介绍 + 在线测试见开放平台「接口文档」（数据源为 [api_pack.json](api_pack.json)，由同一目录生成）；机器可读 [openapi.json](openapi.json) / [swagger.html](swagger.html) / [fields.json](fields.json) |
（生成物，按资产类别分章：行情与选股/可转债/指数/期货/宏观/财务/披露/港美/参考，每接口一节含参数表/输出字段/示例）；逐接口介绍 + 在线测试见开放平台「接口文档」（数据源为 [api_pack.json](api_pack.json)，由同一目录生成）；机器可读 [openapi.json](openapi.json) / [swagger.html](swagger.html) / [fields.json](fields.json) |
| 查某个指标码的说明 | [indicators/](indicators/README.md) | 逐码一页：类型/市场/单位/取数与批量示例（生成物，全量 3,056 码） |
| 先估这次调用多少 EC / 查硬限制 | [LIMITS.md](LIMITS.md) | 单次/批量/限流/重试硬限制与绕行配方；运行时先估后取用 `cli.cost_estimate(...)` |
| 按报错码查处理办法 | [ERRORS.md](ERRORS.md) | 异常层级 + 全部 `code`（含义/可重试/处理建议，生成物） |
| 查数据多久更新、何时算过期 | [DATA_CALENDAR.md](DATA_CALENDAR.md) | 154 个数据集的新鲜度阈值与优先级（生成物） |
| 看版本兼容承诺 / 订阅变更 | [COMPATIBILITY.md](COMPATIBILITY.md) · [changelog.xml](changelog.xml) | MAJOR/MINOR 语义、弃用窗口与迁移表；RSS 变更公告 |
| 理解设计口径 | GUIDE · [核心概念](GUIDE.md#2-核心概念) | 双层 API、目录先行、单位铁律、限流模型 |
| 排查报错 | GUIDE · [故障排查](GUIDE.md#9-故障排查) | 错误家族表 + 按症状查 |
| 让 AI 正确使用本 SDK | [AI.md](AI.md) | MCP server / 装 skill / 文档作上下文 / 报错驱动；提示词模板与安全红线 |
| 给 AI 投喂全文 | [llms.txt](../llms.txt) · [llms-full.txt](../llms-full.txt) | AI 友好索引与接口章节拼接（生成物；全量函数附录见 API.md） |

## 六个高频任务：直接抄可运行的

| 任务 | 可运行示例 | 文档章节 |
|---|---|---|
| 筛高股息且派息可持续 | `examples/05_dividend_screener.py` | GUIDE · 单票菜谱 |
| 看估值贵不贵（历史分位） | `examples/06_indicator_tour.py` | GUIDE · 单票菜谱、核心概念 |
| 扫均线 / 全市场涨跌宽度 | `examples/04_screener.py`、`examples/08_pandas_analysis.py` | GUIDE · 单票菜谱、pandas |
| 监控公告变更 | `examples/10_notice_monitor.py` | GUIDE · 公告变更订阅 |
| 拉三大财务报表 | `examples/11_statements_tour.py` | GUIDE · 单票菜谱、SOLUTIONS · 财报解读 |
| 接入 AI MCP client | `examples/12_mcp_server.py` | README · MCP server、AI · MCP 路径 |

## 阅读路径建议

- **数据分析新手**：README 示例 → `examples/01→04→05` → GUIDE 单票菜谱 → GUIDE 故障排查
- **全市场/工程化用户**：GUIDE 第 5 章（批量取数与 EC）→ `examples/07、08` → GUIDE 配额实测
- **AI agent 开发者**：AI.md → `examples/09` / `examples/12` → 装 skill 或 MCP server → GUIDE 当参考
- **做完整分析（财报/转债/股息）**：SOLUTIONS.md 选场景 → 按四段/四步流程走 → samples/ 看成品

## 维护约定

- API.md / fields.json / api_pack.json / openapi.json / swagger.html / llms*.txt /
  INDICATORS.md / indicators/ / ERRORS.md / DATA_CALENDAR.md / changelog.xml 是生成物：
  改 `tools/gen_*.py` 后重新生成，漂移由 CI 门禁拦截，不手改；
- 公开文档零竞品名、零导流话术（check_leak 与 test_docs 门禁强制）；
- 新示例必须带编号进课程表并在 tests 里端到端覆盖（约定见 [examples/README](../examples/README.md)）；
- 新增/修改接口的设计规范、数据质量三核、EC 与开放平台闭环及六阶段验收清单见 [INTERFACE_SPEC.md](INTERFACE_SPEC.md)；
- 贡献流程见 [CONTRIBUTING](../CONTRIBUTING.md)，安全披露见 [SECURITY](../SECURITY.md)。
